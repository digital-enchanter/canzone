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

from gi.repository import Gio, GLib

from gettext import gettext as _
from json import dump, load
from os import path, replace
from time import time
from urllib.parse import unquote

from lollypop.define import App, LovedFlags, LOLLYPOP_DATA_PATH, ScanType
from lollypop.define import StorageType
from lollypop.logger import Logger
from lollypop.objects_album import Album
from lollypop.objects_track import Track
from lollypop.search_index import SearchIndex, plain
from lollypop.wall_giving import Record, Song
from lollypop.wall_names import names as right_names
from lollypop import wall_order
from lollypop.sqlcursor import SqlCursor

LIBRARY = StorageType.COLLECTION | StorageType.SAVED
# Files without a track number follow each other by name: "01. ...", "02. ..."
IN_ORDER = "tracks.discnumber, tracks.tracknumber, tracks.uri"
STARS = LOLLYPOP_DATA_PATH + "/stars.json"
NOBODY = "('Unknown', 'Various Artists', 'Various', 'VA')"
HEAP = 60

ARTISTS_OF_ALBUM = "(SELECT group_concat(name, ', ') FROM (\
    SELECT artists.name AS name FROM album_artists, artists\
    WHERE album_artists.album_id=albums.rowid\
    AND artists.rowid=album_artists.artist_id))"
ARTISTS_OF_TRACK = "(SELECT group_concat(name, ', ') FROM (\
    SELECT artists.name AS name FROM track_artists, artists\
    WHERE track_artists.track_id=tracks.rowid\
    AND artists.rowid=track_artists.artist_id))"


class Tile:
    """
        One picture on the wall: an album, a song without an album, an artist
    """
    __slots__ = ("kind", "album_id", "track_id", "name", "artists", "year",
                 "count", "starred", "only", "rows", "span", "box", "start",
                 "since", "row", "grow", "grow_from", "grow_to",
                 "grow_since", "value", "behind", "shelf")

    def __init__(self, kind, album_id=0, track_id=0, name="", artists="",
                 year=None, count=1, starred=False, only=None):
        """
            Init tile
            @param kind as str => "album", "song", "artist", "head", "list",
                   "mark" (a letter or a month between the covers)
            @param album_id as int
            @param track_id as int => a "song", or the one song of an album
            @param name as str
            @param artists as str
            @param year as int
            @param count as int => how many songs
            @param starred as bool
            @param only as [int] => only these songs of the album
        """
        self.kind = kind
        self.album_id = album_id
        self.track_id = track_id
        self.name = name
        self.artists = artists or ""
        self.year = year
        self.count = count
        self.starred = starred
        self.only = only
        self.rows = None
        self.span = (1, 1)
        self.box = self.start = None
        self.since = 0
        self.row = None
        self.grow = self.grow_from = self.grow_to = 0
        self.grow_since = 0
        # When it came, or how often it was played: what its page goes by
        self.value = 0
        # A mark: the covers behind it, as many as its picture needs
        self.behind = ()
        # The mark on whose shelf it stands
        self.shelf = None

    @property
    def key(self):
        """
            Whose picture this is
            @return str
        """
        if self.kind == "song":
            return "t%s" % self.track_id
        elif self.kind in ("artist", "head"):
            return "p%s" % self.name
        elif self.kind == "mark":
            return "m%s" % self.name
        return "a%s" % self.album_id

    @property
    def is_music(self):
        """
            True if it can be played as it is
            @return bool
        """
        return self.kind in ("album", "song")


def read(name):
    """
        Read one of our small files
        @param name as str => path
        @return {}
    """
    try:
        if path.exists(name):
            with open(name) as f:
                return load(f)
    except Exception as e:
        Logger.error("wall_library.read(): %s: %s", name, e)
    return {}


def names_of(name, artists):
    """
        A song's name and artists as one would write them. A song without
        tags is called like its file: "Artist - Title.mp3"
        @param name as str
        @param artists as str
        @return (str, str)
    """
    name = name or ""
    if name.lower().endswith((".mp3", ".flac", ".wav", ".m4a", ".ogg",
                              ".opus", ".mp4")):
        name = name[:name.rindex(".")]
    if not artists or artists == "Unknown":
        artists = ""
        if " - " in name:
            (artists, name) = name.split(" - ", 1)
    return (name.strip(), artists.strip())


class Row:
    """
        One song in a list
    """
    __slots__ = ("track_id", "album_id", "name", "artists", "album",
                 "duration", "starred", "uri")

    def __init__(self, track_id, album_id, name, artists, album, duration,
                 loved, uri):
        self.track_id = track_id
        self.album_id = album_id
        (self.name, self.artists) = names_of(
            right_names.get(uri, {}).get("name") or name, artists)
        self.album = "" if album == "Unknown" else album or ""
        self.duration = duration or 0
        self.starred = bool(loved & LovedFlags.LOVED)
        self.uri = uri

    @property
    def record(self):
        """
            What the record it is on is called, or the song itself if it is
            on none: as the tile on the wall is called. Where there is no
            cover, the colour goes by this name
            @return str
        """
        return self.album or self.name

    @property
    def key(self):
        """
            Whose picture this is
            @return str
        """
        if self.album:
            return "a%s" % self.album_id
        return "t%s" % self.track_id


class Library:
    """
        What each page of the wall shows, read from Lollypop's database.
        A song without an album stands on its own: they don't share one grey
        cover called "Unknown". Folders named in the settings are left out of
        the pages, but the search still finds what is in them.
    """

    def __init__(self):
        """
            Init library
        """
        self.__index = None
        self.__dates = {}
        # Whoever wants to know that a star was given or taken
        self.on_star = lambda: None
        # How often songs were played on the other devices: {uri: int}
        self.elsewhere = {}
        self.__to_renew = set()
        self.__make_ready()
        self.__load_stars()
        self.__share_stars()
        App().scanner.connect("scan-finished", self.__on_library_changed)

    def page(self, name, order=None, marks=False):
        """
            A page in an order of somebody's choice. The first one holds
            everything there is
            @param name as str => "recent", "favourites", "popular",
                   "albums", "artists"
            @param order as str/None => None: the page's own
            @param marks as bool => a tile before each letter, month or heap
            @return [Tile]
        """
        own = wall_order.ORDERS[name][0]
        order = order or own
        if name == "recent":
            tiles = self.recent(None)
        else:
            tiles = getattr(self, name)()
        dates = {}
        if name == "albums" and order in (wall_order.NEWEST,
                                          wall_order.OLDEST):
            dates = {t.key: t.value for t in self.recent(None)}

        def date_of(tile):
            if name == "favourites":
                return max(self.__stars.get(k, 0)
                           for k in self.__star_keys(tile))
            return dates.get(tile.key, tile.value) or 0

        def much_of(tile):
            return tile.count if tile.kind == "artist" else tile.value or 0
        if (own, order) == (wall_order.NEWEST, wall_order.OLDEST):
            tiles = tiles[::-1]
        elif order != own or order == wall_order.AZ:
            tiles = wall_order.arrange(tiles, order, date_of)
        if not marks:
            return tiles

        def make(says, behind):
            mark = Tile("mark", name=says, count=len(behind))
            mark.behind = [t.key for t in behind[:wall_order.BEHIND]]
            return mark
        return wall_order.marked(tiles, lambda t: wall_order.head_of(
            t, order, date_of, much_of), make)

    def recent(self, limit=400):
        """
            What came in last
            @param limit as int
            @return [Tile]
        """
        return self.__mixed("mtime", "", limit)

    def popular(self, limit=200):
        """
            What is played most, here and on the devices that share with
            this one
            @param limit as int
            @return [Tile]
        """
        return self.__mixed("popularity", "popularity>0", limit)

    def albums(self):
        """
            Every album, by artist and year
            @return [Tile]
        """
        tiles = self.__albums("")
        tiles.sort(key=lambda t: (not t.artists, t.artists.lower(),
                                  t.year or 0, t.name.lower()))
        return tiles

    def artists(self):
        """
            Every artist, those with the most songs first
            @return [Tile]
        """
        (outside, values) = self.__outside()
        with SqlCursor(App().db) as sql:
            result = sql.execute(
                "SELECT artists.name, count(DISTINCT tracks.rowid) AS n\
                 FROM artists, track_artists, tracks\
                 WHERE track_artists.artist_id=artists.rowid\
                 AND track_artists.track_id=tracks.rowid\
                 AND artists.name NOT IN " + NOBODY + "\
                 AND tracks.storage_type & ?" +
                outside + " GROUP BY artists.rowid\
                 ORDER BY n DESC, artists.name COLLATE NOCASE",
                [LIBRARY] + values)
            return [Tile("artist", name=name, count=n)
                    for (name, n) in result]

    def artists_and_songs(self):
        """
            Every artist, those with the most songs first, and a few of
            their songs, by which an encyclopaedia knows who is meant
            @return [(str, [str])]
        """
        with SqlCursor(App().db) as sql:
            result = sql.execute(
                "SELECT artists.name, group_concat(tracks.name, char(10)),\
                        count(DISTINCT tracks.rowid) AS n\
                 FROM artists, track_artists, tracks\
                 WHERE track_artists.artist_id=artists.rowid\
                 AND track_artists.track_id=tracks.rowid\
                 AND artists.name NOT IN " + NOBODY + "\
                 AND tracks.storage_type & ?\
                 GROUP BY artists.rowid ORDER BY n DESC", (LIBRARY,))
            return [(name, titles.split("\n")[:6])
                    for (name, titles, n) in result]

    def songs(self):
        """
            Every song, A to Z
            @return [Row]
        """
        (outside, values) = self.__outside()
        rows = self.__rows("tracks.storage_type & ?" + outside,
                           [LIBRARY] + values, "tracks.rowid")
        rows.sort(key=lambda row: (plain(row.name), plain(row.artists)))
        return rows

    def favourites(self):
        """
            What has a star, the newest star first. Songs of one album share
            its cover, which then opens on those songs only
            @return [Tile]
        """
        tiles = self.__albums("albums.loved & %d" % LovedFlags.LOVED, False)
        whole = {tile.album_id for tile in tiles}
        groups = {}
        for row in self.__rows("tracks.loved & %d" % LovedFlags.LOVED, [],
                               IN_ORDER):
            if row.album_id not in whole or not row.album:
                groups.setdefault(row.key, []).append(row)
        for rows in groups.values():
            tiles.append(self.tile_for_rows(rows))
        tiles.sort(key=lambda t: -max(self.__stars.get(k, 0)
                                      for k in self.__star_keys(t)))
        return tiles

    def tile_for_rows(self, rows):
        """
            One picture for some songs of one album
            @param rows as [Row]
            @return Tile
        """
        first = rows[0]
        if len(rows) == 1:
            tile = Tile("song" if not first.album else "album",
                        first.album_id, first.track_id, first.name,
                        first.artists, None, 1, first.starred,
                        [first.track_id])
        else:
            tile = Tile("album", first.album_id, 0, first.album,
                        first.artists, None, len(rows), True,
                        [row.track_id for row in rows])
        return tile

    def rows_for(self, tile):
        """
            The songs behind a picture, in order
            @param tile as Tile
            @return [Row]
        """
        if tile.only:
            rows = self.__rows("tracks.rowid IN (%s)" % ",".join(
                str(int(i)) for i in tile.only), [],
                IN_ORDER)
        elif tile.kind == "song":
            rows = self.__rows("tracks.rowid=?", [tile.track_id],
                               "tracks.rowid")
        else:
            rows = self.__rows(
                "tracks.album_id=? AND NOT tracks.loved & %d" %
                LovedFlags.SKIPPED, [tile.album_id],
                IN_ORDER)
        return rows

    def record_for(self, tile, rows):
        """
            The whole record behind a picture, to be told to somebody else
            @param tile as Tile
            @param rows as [Row] => the songs that were meant
            @return Record/None => None if it isn't one, or if one song of
                    several was meant
        """
        if tile.kind != "album":
            return None
        whole = self.rows_for(Tile("album", tile.album_id))
        if not whole or not whole[0].album or len(rows) == 1 < len(whole):
            return None

        def artists_of(row):
            names = App().tracks.get_artists(row.track_id)
            # A name one gave it oneself counts more than the file's
            return names if ", ".join(names) == row.artists else [row.artists]
        return Record(
            whole[0].album, App().albums.get_artists(tile.album_id),
            [Song(App().tracks.get_discnumber(row.track_id),
                  App().tracks.get_number(row.track_id),
                  row.name, artists_of(row), row.duration) for row in whole])

    def rows_for_ids(self, track_ids):
        """
            Songs by their numbers, in the order given
            @param track_ids as [int]
            @return [Row]
        """
        if not track_ids:
            return []
        rows = {row.track_id: row for row in self.__rows(
            "tracks.rowid IN (%s)" % ",".join(str(int(i))
                                              for i in track_ids),
            [], "tracks.rowid")}
        return [rows[i] for i in track_ids if i in rows]

    def rows_for_uris(self, uris):
        """
            Songs by their files
            @param uris as [str]
            @return {str: Row}
        """
        rows = {}
        uris = list(dict.fromkeys(uris))
        for i in range(0, len(uris), 400):
            part = uris[i:i + 400]
            for row in self.__rows("tracks.uri IN (%s)" % ",".join(
                    "?" * len(part)), part, "tracks.rowid"):
                rows[row.uri] = row
        return rows

    def rows_for_artist(self, name):
        """
            An artist's songs, by album
            @param name as str
            @return [Row]
        """
        return self.__rows(
            "tracks.rowid IN (SELECT track_id FROM track_artists, artists\
             WHERE artists.rowid=artist_id AND artists.name=?)", [name],
            "albums.year, albums.name, " + IN_ORDER)

    def tiles_for_albums(self, album_ids):
        """
            Pictures for albums, in the order given
            @param album_ids as [int]
            @return [Tile]
        """
        if not album_ids:
            return []
        tiles = {tile.album_id: tile for tile in self.__albums(
            "albums.rowid IN (%s)" % ",".join(str(int(i))
                                              for i in album_ids), False)}
        return [tiles[i] for i in album_ids if i in tiles]

    def search(self, typed, limit=200):
        """
            Search the whole library
            @param typed as str
            @param limit as int => songs at most
            @return ([artist name], [album id], [track id], name used or None)
        """
        if self.__index is None:
            self.__index = self.__load_index()
        (index, names) = self.__index
        (artist_ids, album_ids, track_ids, name) =\
            index.search(typed, LIBRARY, limit)
        return ([names[i] for i in artist_ids], album_ids, track_ids, name)

    def count_for_artist(self, name):
        """
            How many songs an artist has
            @param name as str
            @return int
        """
        with SqlCursor(App().db) as sql:
            return sql.execute(
                "SELECT count(DISTINCT track_id) FROM track_artists, artists\
                 WHERE artists.rowid=artist_id AND artists.name=?",
                (name,)).fetchone()[0]

    def set_star(self, tile, starred):
        """
            Give a picture a star, or take it. An album with several songs
            gets it as an album; otherwise the song does
            @param tile as Tile
            @param starred as bool
        """
        flag = LovedFlags.LOVED if starred else LovedFlags.NONE
        if tile.only and tile.count > 1:
            for track_id in tile.only:
                App().tracks.set_loved(track_id, flag)
        elif tile.kind == "song" or tile.count == 1:
            self.__star_song(tile.track_id or
                             self.rows_for(tile)[0].track_id, flag)
        else:
            App().albums.set_loved(tile.album_id, flag)
        tile.starred = starred
        self.__note_star(self.__star_keys(tile), starred)

    def set_star_for_row(self, row, starred):
        """
            Give a song a star, or take it
            @param row as Row
            @param starred as bool
        """
        self.__star_song(row.track_id, LovedFlags.LOVED if starred
                         else LovedFlags.NONE)
        row.starred = starred
        self.__note_star(["t%s" % row.track_id], starred)

    def renew(self, uris):
        """
            Read songs again: their names were put right
            @param uris as [str]
        """
        uris = list(uris)
        with SqlCursor(App().db, True) as sql:
            for uri in uris:
                found = sql.execute("SELECT mtime FROM tracks WHERE uri=?",
                                    (uri,)).fetchone()
                try:
                    date = int(path.getmtime(unquote(uri[7:])))
                except OSError:
                    continue
                # Not earlier than the file, or it would be read once more
                App().scanner.kept_dates[uri] = max(
                    date, found[0] if found else 0)
                sql.execute("UPDATE tracks SET mtime=0 WHERE uri=?", (uri,))
        if App().scanner.is_locked():
            # A second reading would stop the first, in the middle
            self.__to_renew.update(uris)
        elif uris:
            App().scanner.update(ScanType.NEW_FILES, uris)

    def misnamed(self):
        """
            Songs whose right name hasn't reached the library yet
            @return [str] => uris
        """
        with SqlCursor(App().db) as sql:
            return [uri for (uri, name) in sql.execute(
                "SELECT uri, name FROM tracks")
                if (right_names.get(uri) or {}).get("name", name) != name]

    def all_uris(self):
        """
            Every song's file
            @return [str]
        """
        with SqlCursor(App().db) as sql:
            return [uri for (uri,) in sql.execute(
                "SELECT uri FROM tracks WHERE storage_type & ?", (LIBRARY,))]

    def starred_uris(self):
        """
            Every song with a star of its own, the newest star last
            @return [str]
        """
        rows = self.__rows("tracks.loved & %d" % LovedFlags.LOVED, [],
                           IN_ORDER)
        rows.sort(key=lambda r: self.__stars.get("t%s" % r.track_id, 0))
        return [row.uri for row in rows]

    def give_stars(self, uris):
        """
            Give many songs a star at once, the first the newest
            @param uris as [str]
            @return int => how many songs there were
        """
        rows = self.rows_for_uris(uris)
        when = int(time())
        with SqlCursor(App().db, True) as sql:
            for (i, uri) in enumerate(uris):
                if uri in rows:
                    sql.execute("UPDATE tracks SET loved=? WHERE uri=?",
                                (LovedFlags.LOVED, uri))
                    self.__stars["t%s" % rows[uri].track_id] = when - i
            # An album that is only this song has it too
            sql.execute(
                "UPDATE albums SET loved=? WHERE name!='Unknown'\
                 AND rowid IN (SELECT album_id FROM tracks GROUP BY album_id\
                 HAVING count(*)=1 AND max(loved)=?)",
                (LovedFlags.LOVED, LovedFlags.LOVED))
        self.__note_star([], True)
        return len(rows)

    def star_times(self):
        """
            When stars were given
            @return {str: int} => "t12" or "a3": seconds since 1970
        """
        return dict(self.__stars)

    def take_stars(self, on, off, albums):
        """
            Stars that were given and taken on another device
            @param on as {str: int} => uri: when it was given there
            @param off as [str] => uris
            @param albums as {str: (bool, int)} => the uri of one of its songs
        """
        with SqlCursor(App().db, True) as sql:
            for (uris, flag) in ((on, LovedFlags.LOVED),
                                 (off, LovedFlags.NONE)):
                for uri in uris:
                    row = sql.execute("SELECT rowid, album_id FROM tracks\
                                       WHERE uri=?", (uri,)).fetchone()
                    if row is None:
                        continue
                    sql.execute("UPDATE tracks SET loved=? WHERE rowid=?",
                                (flag, row[0]))
                    # An album that is only this song has it too
                    sql.execute("UPDATE albums SET loved=? WHERE rowid=?\
                                 AND name!='Unknown' AND (SELECT count(*)\
                                 FROM tracks WHERE album_id=albums.rowid)=1",
                                (flag, row[1]))
                    if flag == LovedFlags.LOVED:
                        self.__stars["t%s" % row[0]] = on[uri]
                    else:
                        self.__stars.pop("t%s" % row[0], None)
            for (uri, (starred, at)) in albums.items():
                row = sql.execute("SELECT album_id FROM tracks WHERE uri=?",
                                  (uri,)).fetchone()
                if row is not None:
                    sql.execute("UPDATE albums SET loved=? WHERE rowid=?", (
                        LovedFlags.LOVED if starred else LovedFlags.NONE,
                        row[0]))
                    if starred:
                        self.__stars["a%s" % row[0]] = at
                    else:
                        self.__stars.pop("a%s" % row[0], None)
        self.__note_star([], True)

    def take_in_stars(self):
        """
            Stars that came from another player, as a list of files left
            beside the library. Done once
        """
        name = LOLLYPOP_DATA_PATH + "/stars-to-give.json"
        uris = read(name)
        if uris:
            count = self.give_stars(list(uris))
            Logger.info("Library::take_in_stars(): %d of %d", count,
                        len(uris))
            replace(name, LOLLYPOP_DATA_PATH + "/stars-given.json")

    def set_starred_uris(self, uris):
        """
            Give these songs a star, in this order, and take all others'
            @param uris as [str]
        """
        wanted = self.rows_for_uris(uris)
        for uri in self.starred_uris():
            if uri not in wanted:
                self.set_star_for_row(self.rows_for_uris([uri])[uri], False)
        self.give_stars([uri for uri in uris if uri in wanted and
                         not wanted[uri].starred])

    def wanting(self):
        """
            What has no cover, no artist or no album. Takes a second or two:
            it looks into the files
            @return [(str, Tile, [Row])] => "cover" or "names", what, songs
        """
        from lollypop.wall_names import has_picture, picture_of
        result = []
        (outside, values) = self.__outside()
        rows = {}
        for row in self.__rows("tracks.storage_type & ?" + outside,
                               [LIBRARY] + values, IN_ORDER):
            rows.setdefault(row.key, []).append(row)
        for (key, songs) in rows.items():
            tile = self.tile_for_rows(songs)
            if songs[0].album:
                (tile.name, tile.only) = (songs[0].album, None)
                has = picture_of(r.uri for r in songs) or self.__has_cover(
                    songs[0].album_id) or any(has_picture(r.uri)
                                              for r in songs[:3])
            else:
                has = picture_of([songs[0].uri]) or has_picture(songs[0].uri)
            if not has:
                result.append(("cover", tile, songs))
            elif not songs[0].album or not songs[0].artists:
                result.append(("names", tile, songs))
        return result

    def __has_cover(self, album_id):
        """
            True if there is a cover for an album outside its songs
            @param album_id as int
            @return bool
        """
        album = Album(album_id)
        uri = App().album_art.get_uri(album)
        try:
            if uri is not None and path.getsize(unquote(uri[7:])) > 0:
                return True
            return App().albums.get_uri_count(album.uri) == 1 and any(
                u.lower().endswith((".jpg", ".jpeg", ".png"))
                for u in App().album_art.get_uris(album))
        except (OSError, TypeError):
            return False

    def is_starred(self, track_id):
        """
            True if the song has a star
            @param track_id as int
            @return bool
        """
        return bool((App().tracks.get_loved(track_id) or 0) &
                    LovedFlags.LOVED)

    def album_for(self, tile):
        """
            What the player plays for a picture
            @param tile as Tile
            @return Album
        """
        return self.albums_for([tile])[0]

    def albums_for(self, tiles):
        """
            What the player plays for pictures: their songs in the order the
            wall shows them
            @param tiles as [Tile]
            @return [Album]
        """
        songs = {}
        whole = {tile.album_id for tile in tiles
                 if not tile.only and tile.kind == "album"}
        with SqlCursor(App().db) as sql:
            for (track_id, album_id) in sql.execute(
                    "SELECT rowid, album_id FROM tracks\
                     WHERE album_id IN (%s) AND NOT loved & %d\
                     ORDER BY album_id, %s" % (
                         ",".join(str(int(i)) for i in whole),
                         LovedFlags.SKIPPED, IN_ORDER)):
                songs.setdefault(album_id, []).append(track_id)
        albums = []
        for tile in tiles:
            album = Album(tile.album_id)
            ids = tile.only or ([tile.track_id] if tile.kind == "song"
                                else songs.get(tile.album_id, []))
            album.set_tracks([Track(i, album) for i in ids], False)
            albums.append(album)
        return albums

#######################
# PRIVATE             #
#######################
    def __mixed(self, order, wanted, limit):
        """
            Albums and songs without an album together
            @param order as str => "mtime" or "popularity"
            @param wanted as str => SQL
            @param limit as int
            @return [Tile]
        """
        (outside, values) = self.__outside()
        more = self.__played_elsewhere() if order == "popularity" else {}
        # With other devices' plays more may be wanted than was played here
        condition = " HAVING sum(tracks.%s)>0" % order if wanted and\
            not more else ""
        songs = " AND tracks." + wanted if wanted and not more else ""
        with SqlCursor(App().db) as sql:
            # How often a record was played: all its songs' plays, as on the
            # phone. Lollypop's own number for albums is a weight
            what = "albums.mtime" if order == "mtime" else\
                "sum(tracks.popularity)"
            found = [(value, "a", rowid, uri)
                     for (value, rowid, uri) in sql.execute(
                "SELECT %s, albums.rowid, min(tracks.uri)\
                 FROM albums, tracks WHERE tracks.album_id=albums.rowid\
                 AND albums.name!='Unknown' AND albums.storage_type & ?%s\
                 GROUP BY albums.rowid%s" % (what, outside, condition),
                [LIBRARY] + values)]
            found += [(value, "t", rowid, uri)
                      for (value, rowid, uri) in sql.execute(
                "SELECT tracks.%s, tracks.rowid, tracks.uri\
                 FROM albums, tracks WHERE tracks.album_id=albums.rowid\
                 AND albums.name='Unknown' AND tracks.storage_type & ?%s%s"
                % (order, songs, outside), [LIBRARY] + values)]
        if more:
            found = [((value or 0) + more.get((kind, rowid), 0), kind, rowid,
                      uri) for (value, kind, rowid, uri) in found]
            found = [x for x in found if x[0] > 0]
        if order == "mtime":
            found = self.__true_dates(found)
        found = [x[:3] for x in found]
        found.sort(key=lambda x: (-(x[0] or 0), x[1], -x[2]))
        found = found[:limit]
        albums = {t.album_id: t for t in self.tiles_for_albums(
            [i for (v, kind, i) in found if kind == "a"])}
        rows = {r.track_id: r for r in self.rows_for_ids(
            [i for (v, kind, i) in found if kind == "t"])}
        tiles = []
        for (value, kind, i) in found:
            if kind == "a" and i in albums:
                tiles.append(albums[i])
            elif kind == "t" and i in rows:
                row = rows[i]
                tiles.append(Tile("song", row.album_id, i, row.name,
                                  row.artists, None, 1, row.starred))
            else:
                continue
            tiles[-1].value = value or 0
        return tiles

    def __played_elsewhere(self):
        """
            How often records, and songs without one, were played on the
            other devices
            @return {(str, int): int} => ("a", album) or ("t", song)
        """
        more = {}
        uris = list(self.elsewhere)
        with SqlCursor(App().db) as sql:
            for i in range(0, len(uris), 500):
                some = uris[i:i + 500]
                for (uri, rowid, album_id, name) in sql.execute(
                        "SELECT tracks.uri, tracks.rowid, albums.rowid,\
                                albums.name FROM tracks, albums\
                         WHERE albums.rowid=tracks.album_id\
                         AND tracks.uri IN (%s)" % ",".join(
                             "?" * len(some)), some):
                    key = ("t", rowid) if name == "Unknown" else\
                        ("a", album_id)
                    more[key] = more.get(key, 0) + self.elsewhere[uri]
        return more

    def __true_dates(self, found):
        """
            When a heap of music got the same date, that was the day the
            library was read again (after files were renamed, say), not the
            day it came: then each file's own date counts
            @param found as [(int, str, int, str)]
            @return [(int, str, int, str)]
        """
        days = {}
        for (date, kind, rowid, uri) in found:
            day = (date or 0) // 86400
            days[day] = days.get(day, 0) + 1
        result = []
        for (date, kind, rowid, uri) in found:
            if days[(date or 0) // 86400] > HEAP:
                if uri not in self.__dates:
                    try:
                        self.__dates[uri] = int(path.getmtime(
                            unquote(uri[7:])))
                    except OSError:
                        self.__dates[uri] = 0
                date = min(date, self.__dates[uri] or date)
            result.append((date, kind, rowid, uri))
        return result

    def __albums(self, wanted, leave_out=True):
        """
            Pictures for albums
            @param wanted as str => SQL
            @param leave_out as bool => respect the folders left out
            @return [Tile]
        """
        (outside, values) = self.__outside() if leave_out else ("", [])
        with SqlCursor(App().db) as sql:
            result = sql.execute(
                "SELECT albums.rowid, albums.name, albums.year,\
                        albums.loved, count(tracks.rowid),\
                        min(tracks.rowid), max(tracks.loved), " +
                ARTISTS_OF_ALBUM + ", (SELECT " + ARTISTS_OF_TRACK + "\
                          FROM tracks WHERE album_id=albums.rowid LIMIT 1)\
                 FROM albums, tracks WHERE tracks.album_id=albums.rowid\
                 AND albums.name!='Unknown' AND albums.storage_type & ?" +
                (" AND " + wanted if wanted else "") + outside +
                " GROUP BY albums.rowid", [LIBRARY] + values)
            tiles = []
            for (rowid, name, year, loved, count, track_id, track_loved,
                 artists, performers) in result:
                if not artists or artists == "Unknown":
                    artists = performers if performers != "Unknown" else ""
                star = track_loved if count == 1 else loved
                tiles.append(Tile(
                    "album", rowid, track_id if count == 1 else 0, name,
                    artists, year, count,
                    bool((star or 0) & LovedFlags.LOVED)))
            return tiles

    def __rows(self, wanted, values, order):
        """
            Songs
            @param wanted as str => SQL
            @param values as []
            @param order as str => SQL
            @return [Row]
        """
        with SqlCursor(App().db) as sql:
            result = sql.execute(
                "SELECT tracks.rowid, tracks.album_id, tracks.name, " +
                ARTISTS_OF_TRACK + ", albums.name, tracks.duration,\
                        tracks.loved, tracks.uri\
                 FROM tracks, albums WHERE albums.rowid=tracks.album_id\
                 AND " + wanted + " ORDER BY " + order, values)
            return [Row(*values) for values in result]

    def __outside(self):
        """
            SQL that leaves out the folders named in the settings
            @return (str, [str])
        """
        (condition, values) = ("", [])
        try:
            folders = App().settings.get_value("left-out-folders")
        except Exception:
            folders = []
        for uri in App().settings.get_music_uris():
            for folder in folders:
                condition += " AND tracks.uri NOT LIKE ? ESCAPE '|'"
                # Written as the scanner wrote it: letters like "ł" and
                # signs like "&" look otherwise in an address
                start = Gio.File.new_for_uri(uri).resolve_relative_path(
                    folder).get_uri() + "/"
                for sign in "|%_":
                    start = start.replace(sign, "|" + sign)
                values.append(start + "%")
        return (condition, values)

    def __load_index(self):
        """
            Read every name in the library for the search
            @return (SearchIndex, {id: name})
        """
        with SqlCursor(App().db) as sql:
            songs = [(i, album_id, storage_type,
                      right_names.get(uri, {}).get("name") or name,
                      artists, album) for (i, album_id, storage_type, name,
                                           artists, album, uri)
                     in sql.execute(
                "SELECT tracks.rowid, tracks.album_id, tracks.storage_type,\
                        tracks.name, " + ARTISTS_OF_TRACK + ",\
                        CASE albums.name WHEN 'Unknown' THEN ''\
                             ELSE albums.name END, tracks.uri\
                 FROM tracks, albums WHERE albums.rowid=tracks.album_id\
                 ORDER BY albums.year, albums.name,\
                          tracks.discnumber, tracks.tracknumber")]
            albums = list(sql.execute(
                "SELECT albums.rowid, albums.storage_type, albums.name, " +
                ARTISTS_OF_ALBUM + " FROM albums\
                 WHERE albums.name!='Unknown'\
                 ORDER BY albums.year, albums.name"))
            artists = list(sql.execute(
                "SELECT artists.rowid, max(tracks.storage_type),\
                        artists.name\
                 FROM artists, track_artists, tracks\
                 WHERE track_artists.artist_id=artists.rowid\
                 AND track_artists.track_id=tracks.rowid\
                 AND artists.name!='Unknown' GROUP BY artists.rowid\
                 ORDER BY count(*) DESC"))
        return (SearchIndex(songs, albums, artists),
                {i: name for (i, storage_type, name) in artists})

    def __star_keys(self, tile):
        """
            Under which names a picture's star is noted
            @param tile as Tile
            @return [str]
        """
        if tile.only:
            return ["t%s" % i for i in tile.only]
        elif tile.kind == "song" or tile.count == 1:
            return ["t%s" % (tile.track_id or 0)]
        return ["a%s" % tile.album_id]

    def __star_song(self, track_id, flag):
        """
            Mark a song; an album that is only this song goes with it
            @param track_id as int
            @param flag as int
        """
        App().tracks.set_loved(track_id, flag)
        album_id = App().tracks.get_album_id(track_id)
        with SqlCursor(App().db) as sql:
            (count, name) = sql.execute(
                "SELECT count(*), max(albums.name) FROM tracks, albums\
                 WHERE albums.rowid=tracks.album_id AND album_id=?",
                (album_id,)).fetchone()
        if count == 1 and name != "Unknown":
            App().albums.set_loved(album_id, flag)

    def __share_stars(self):
        """
            The old window put the star of a single on its album. Give it to
            the song as well, so that it shows wherever the song does
        """
        with SqlCursor(App().db, True) as sql:
            sql.execute(
                "UPDATE tracks SET loved=? WHERE NOT loved & ?\
                 AND album_id IN (SELECT albums.rowid FROM albums, tracks\
                 WHERE tracks.album_id=albums.rowid AND albums.loved & ?\
                 AND albums.name!='Unknown' GROUP BY albums.rowid\
                 HAVING count(*)=1)", (LovedFlags.LOVED, LovedFlags.LOVED,
                                       LovedFlags.LOVED))

    def __note_star(self, keys, starred):
        """
            Keep the moment a star was given, for the order of Favourites.
            The star itself is in Lollypop's database
            @param keys as [str]
            @param starred as bool
        """
        for key in keys:
            if starred:
                self.__stars[key] = int(time())
            else:
                self.__stars.pop(key, None)
        try:
            # Whole or not at all: the power may go in the middle
            with open(STARS + "~", "w") as f:
                dump(self.__stars_by_file(), f, ensure_ascii=False)
            replace(STARS + "~", STARS)
        except Exception as e:
            Logger.error("Library::__note_star(): %s", e)
        self.on_star()

    def __on_library_changed(self, *ignore):
        """
            Read the names again at the next search. Songs that were read
            again have other numbers now
        """
        self.__index = None
        self.__load_stars()
        if self.__to_renew:
            (uris, self.__to_renew) = (self.__to_renew, set())
            GLib.idle_add(lambda: self.renew(uris))

    def __make_ready(self):
        """
            Two paths Lollypop has no short way to: with thousands of albums
            each page took seconds. And its word for "Unknown", which it
            wrote in the language of whoever used it
        """
        words = {_("Unknown"), "Unknown"} - {"Unknown"}
        with SqlCursor(App().db, True) as sql:
            sql.execute("CREATE INDEX IF NOT EXISTS canzone_album\
                         ON tracks(album_id)")
            sql.execute("CREATE INDEX IF NOT EXISTS canzone_uri\
                         ON tracks(uri)")
            for word in words:
                for table in ("albums", "artists"):
                    sql.execute("UPDATE %s SET name='Unknown'\
                                 WHERE name=?" % table, (word,))

    def __load_stars(self):
        """
            When stars were given: kept under the songs' files, because
            their numbers change, and used under their numbers
        """
        (songs, albums) = self.__numbers()
        (self.__stars, self.__elsewhere) = ({}, {})
        for (key, at) in read(STARS).items():
            (kind, name) = (key[0], key[1:])
            if name.isdigit():
                self.__stars[key] = at
            elif name in (songs if kind == "t" else albums):
                self.__stars["%s%s" % (kind, (
                    songs if kind == "t" else albums)[name])] = at
            else:
                # On a drive that isn't here now, perhaps
                self.__elsewhere[key] = at

    def __stars_by_file(self):
        """
            See __load_stars()
            @return {str: int}
        """
        (songs, albums) = self.__numbers()
        names = {"t%s" % i: "t" + uri for (uri, i) in songs.items()}
        names.update(("a%s" % i, "a" + uri) for (uri, i) in albums.items())
        return dict(self.__elsewhere, **{
            names[key]: at for (key, at) in self.__stars.items()
            if key in names})

    def __numbers(self):
        """
            Files and their numbers
            @return ({str: int}, {str: int}) => songs; albums by their first
        """
        with SqlCursor(App().db) as sql:
            return (dict(sql.execute("SELECT uri, rowid FROM tracks")),
                    dict(sql.execute("SELECT min(uri), album_id FROM tracks\
                                      GROUP BY album_id")))
