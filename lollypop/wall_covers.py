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

import cairo
from gi.repository import Gdk, GdkPixbuf, GLib, GObject

from collections import OrderedDict
from colorsys import hls_to_rgb, rgb_to_hls
from hashlib import md5
from glob import glob
from math import ceil
from os import listdir, path, unlink
from re import compile as pattern
from threading import Condition, Thread
from time import time

from lollypop.artwork_manager import write_picture
from lollypop.define import App, ArtBehaviour, CACHE_PATH
from lollypop.logger import Logger
from lollypop.objects_album import Album
from lollypop.sqlcursor import SqlCursor
from lollypop.wall_library import names_of
from lollypop.wall_lookup import first_of

SQUARE = ArtBehaviour.CACHE | ArtBehaviour.CROP_SQUARE
THUMB = 48
STEP = 64         # px from one size of the pictures to the next
ROOM = 96000000   # bytes the wall's covers may take, if more aren't in sight
MADE = pattern(r"^.+_(\d{2,4})(?:_\d{2,4})?\.(?:jpg|png)$")
# Lollypop's own sizes, once and twice as fine
OTHERS = {n * k for n in (50, 100, 150, 200, 300, 400, 900) for k in (1, 2)}


class Cover:
    """
        A picture ready to be drawn
    """
    __slots__ = ("surface", "size", "thumb", "thumb_size", "color")

    def __init__(self, surface, size, thumb, thumb_size, color):
        """
            Init cover
            @param surface as cairo.Surface
            @param size as float => how wide it is drawn at its own size
            @param thumb as cairo.Surface
            @param thumb_size as float
            @param color as str
        """
        self.surface = surface
        self.size = size
        self.thumb = thumb
        self.thumb_size = thumb_size
        self.color = color


class Covers(GObject.Object):
    """
        Loads pictures beside the window's own work, the last asked for
        first: that is what is being looked at
    """
    __gsignals__ = {
        "loaded": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }
    KEPT = 280
    # How many hang in the window now: many on a large screen
    in_sight = 0

    def __init__(self):
        """
            Init loader
        """
        GObject.Object.__init__(self)
        self.__kept = OrderedDict()
        self.__missing = set()
        self.__asked = []
        self.__at_work = {}
        self.__bell = Condition()
        self.__ready = []
        self.__delivering = False
        self.__scale = 1
        self.__window = None
        self.__sizes = {"": 372, "@big": 720}
        App().album_art.connect("album-artwork-changed",
                                lambda x, i, *y: self.forget("a%s" % i))
        App().artist_art.connect("artist-artwork-changed",
                                 lambda x, name, *y: self.forget("p" + name))
        for i in range(4):
            Thread(target=self.__work, name="covers-%d" % i,
                   daemon=True).start()
        GLib.timeout_add_seconds(90, lambda: Thread(
            target=tidy, args=(CACHE_PATH, time()),
            daemon=True).start())

    def set_sizes(self, size, big, scale, window):
        """
            Set how large pictures are needed
            @param size as int => logical px, on the wall
            @param big as int => logical px, in an opened album
            @param scale as int
            @param window as Gdk.Window
        """
        # In steps: each size has files of its own, and the size goes with
        # the window's width
        sizes = {"": in_steps(size * scale), "@big": in_steps(big * scale)}
        self.__window = window
        if sizes != self.__sizes or scale != self.__scale:
            self.__sizes = sizes
            self.__scale = scale
            self.__kept.clear()
            with self.__bell:
                self.__asked.clear()
                self.__at_work.clear()

    def get(self, key, big=False):
        """
            Get a picture, and ask for it if it isn't there yet
            @param key as str => "a12" album, "t34" song, "pName" artist
            @param big as bool
            @return Cover/None
        """
        name = key + "@big" if big else key
        if name in self.__kept:
            self.__kept.move_to_end(name)
            return self.__kept[name]
        if key not in self.__missing:
            with self.__bell:
                if name in self.__at_work:
                    return None
                if name in self.__asked:
                    self.__asked.remove(name)
                self.__asked.append(name)
                del self.__asked[:-160]
                self.__bell.notify()
        return None

    def save(self, key, size, done):
        """
            Put a picture into a file, for others on the desktop
            @param key as str
            @param size as int => px
            @param done as callable => (str, str/None): the key, the file
        """
        def work():
            name = None
            try:
                pixbuf = self.__load(key, size)
                if pixbuf is not None:
                    name = "%s/widget-%s.jpg" % (
                        CACHE_PATH, md5(key.encode("utf-8")).hexdigest())
                    write_picture(pixbuf, name, 92)
                    # Only the newest few are kept
                    for old in sorted(glob(CACHE_PATH + "/widget-*.jpg"),
                                      key=path.getmtime)[:-6]:
                        unlink(old)
            except Exception as e:
                Logger.warning("Covers::save(): %s: %s", key, e)
            GLib.idle_add(done, key, name)
        Thread(target=work, daemon=True).start()

    @property
    def size(self):
        """
            How large the wall's pictures are made: these lie ready
            @return int => px
        """
        return self.__sizes[""]

    def load(self, key, size):
        """
            Get a picture at once, for another thread than the window's
            @param key as str
            @param size as int => px
            @return GdkPixbuf.Pixbuf/None
        """
        return self.__load(key, size)

    def is_missing(self, key):
        """
            True if there is no picture for this
            @param key as str
            @return bool
        """
        return key in self.__missing

    def forget(self, key):
        """
            Load a picture again: it changed
            @param key as str
        """
        self.__missing.discard(key)
        for name in (key, key + "@big"):
            self.__kept.pop(name, None)
        with self.__bell:
            self.__asked = [n for n in self.__asked
                            if n not in (key, key + "@big")]
            for name in (key, key + "@big"):
                self.__at_work.pop(name, None)
        self.emit("loaded", key)

#######################
# PRIVATE             #
#######################
    def __work(self):
        """
            Load pictures, for ever
        """
        while True:
            with self.__bell:
                while not self.__asked:
                    self.__bell.wait()
                name = self.__asked.pop()
                (key, big) = (name[:-4], "@big") if name.endswith("@big")\
                    else (name, "")
                size = self.__sizes[big]
                # Whoever holds this may put the picture up. A picture that
                # changed meanwhile, or another size, takes it away
                turn = self.__at_work[name] = object()
            pixbuf = thumb = color = None
            try:
                pixbuf = self.__load(key, size)
                if pixbuf is not None:
                    small = min(size, THUMB * self.__scale)
                    thumb = pixbuf.scale_simple(small, small,
                                                GdkPixbuf.InterpType.BILINEAR)
                    color = color_of(pixbuf)
            except Exception as e:
                Logger.warning("Covers::__work(): %s: %s", key, e)
            self.__ready.append((name, key, size, pixbuf, thumb, color, turn))
            if not self.__delivering:
                self.__delivering = True
                GLib.idle_add(self.__deliver,
                              priority=GLib.PRIORITY_DEFAULT_IDLE - 50)

    def __load(self, key, size):
        """
            Get a picture from Lollypop, or from a song's own file
            @param key as str
            @param size as int
            @return GdkPixbuf.Pixbuf
        """
        (kind, name) = (key[0], key[1:])
        if kind == "a":
            pixbuf = App().album_art.get(Album(int(name)), size, size, 1,
                                         SQUARE)
            return pixbuf or self.__load_artist("album_id=?", name, size)
        elif kind == "p":
            return App().artist_art.get(name, size, size, 1, SQUARE) or\
                self.__load_record(name, size)
        with SqlCursor(App().db) as sql:
            row = sql.execute("SELECT uri FROM tracks WHERE rowid=?",
                              (int(name),)).fetchone()
        if row is None:
            return None
        kept = "%s/song2-%s_%s.jpg" % (
            CACHE_PATH, md5(row[0].encode("utf-8")).hexdigest(), size)
        if path.exists(kept):
            return GdkPixbuf.Pixbuf.new_from_file(kept)
        pixbuf = App().album_art.get_from_song(row[0], size)
        if pixbuf is not None:
            write_picture(pixbuf, kept, 95)
        return pixbuf or self.__load_artist("tracks.rowid=?", name, size)

    def __load_record(self, name, size):
        """
            No photograph of an artist: one of the records, the newest that
            has a picture
            @param name as str
            @param size as int
            @return GdkPixbuf.Pixbuf/None
        """
        with SqlCursor(App().db) as sql:
            rows = sql.execute(
                "SELECT DISTINCT CASE WHEN albums.name='Unknown'\
                        THEN 't' || tracks.rowid\
                        ELSE 'a' || albums.rowid END\
                 FROM tracks, albums, track_artists, artists\
                 WHERE artists.name=? AND artist_id=artists.rowid\
                 AND track_id=tracks.rowid AND albums.rowid=tracks.album_id\
                 ORDER BY albums.name='Unknown', albums.year DESC,\
                          tracks.rowid LIMIT 5", (name,)).fetchall()
        for (key,) in rows:
            pixbuf = self.__load(key, size)
            if pixbuf is not None:
                return pixbuf
        return None

    def __load_artist(self, wanted, number, size):
        """
            No cover: the artist's photograph, if there is one here
            @param wanted as str => SQL
            @param number as str
            @param size as int
            @return GdkPixbuf.Pixbuf/None
        """
        with SqlCursor(App().db) as sql:
            rows = sql.execute(
                "SELECT tracks.name, (SELECT group_concat(artists.name, ';')\
                 FROM track_artists, artists WHERE artists.rowid=artist_id\
                 AND track_id=tracks.rowid) FROM tracks WHERE " + wanted +
                " LIMIT 1", (int(number),)).fetchall()
        for (title, artists) in rows:
            names = [n for n in (artists or "").split(";")
                     if n not in ("", "Unknown", "Various Artists")]
            if not names:
                # "Burial - Forgive.mp3"
                first = names_of(title, "")[1]
                names = [first, first_of(first)] if first else []
            for name in names:
                if App().artist_art.get_path(name) is not None:
                    return App().artist_art.get(name, size, size, 1, SQUARE)
        return None

    def __deliver(self):
        """
            Hand loaded pictures to the window, a few at a time
            @return bool
        """
        end = GLib.get_monotonic_time() + 8000
        while self.__ready:
            (name, key, size, pixbuf, thumb, color,
             turn) = self.__ready.pop(0)
            with self.__bell:
                if self.__at_work.get(name) is not turn:
                    continue
                del self.__at_work[name]
            if pixbuf is None:
                self.__missing.add(key)
            elif size in self.__sizes.values():
                self.__kept[name] = Cover(
                    self.__surface(pixbuf),
                    pixbuf.get_width() / self.__scale,
                    self.__surface(thumb),
                    thumb.get_width() / self.__scale, color)
                room = ROOM // (4 * self.__sizes[""] ** 2)
                while len(self.__kept) > max(min(self.KEPT, room),
                                             2 * self.in_sight):
                    self.__kept.popitem(last=False)
            self.emit("loaded", key)
            if GLib.get_monotonic_time() > end:
                return True
        self.__delivering = False
        if self.__ready:
            # One came in between: it saw us still at work
            self.__delivering = True
            return True
        return False

    def __surface(self, pixbuf):
        """
            Put a picture where the screen can draw it fastest
            @param pixbuf as GdkPixbuf.Pixbuf
            @return cairo.Surface
        """
        image = Gdk.cairo_surface_create_from_pixbuf(pixbuf, self.__scale,
                                                     self.__window)
        if self.__window is None:
            return image
        surface = self.__window.create_similar_surface(
            cairo.CONTENT_COLOR,
            max(1, round(pixbuf.get_width() / self.__scale)),
            max(1, round(pixbuf.get_height() / self.__scale)))
        cr = cairo.Context(surface)
        cr.set_source_surface(image, 0, 0)
        cr.paint()
        return surface


def in_steps(size):
    """
        A size a picture is made in: a little larger than it is needed
        @param size as float => px
        @return int
    """
    return max(1, ceil(size / STEP)) * STEP


def tidy(folder, today):
    """
        Pictures in sizes nobody asks for any more, or not for a month, go:
        they are made again when they are needed
        @param folder as str => only what is called name_width_height.jpg
        @param today as float
        @return int => how many went
    """
    gone = 0
    for name in listdir(folder) if path.isdir(folder) else []:
        size = MADE.match(name)
        if size is None:
            continue
        file = "%s/%s" % (folder, name)
        try:
            days = (today - max(path.getmtime(file),
                                path.getatime(file))) / 86400
            wide = int(size.group(1))
            if days > 30 or days > 1 and wide % STEP and wide not in OTHERS:
                unlink(file)
                gone += 1
        except OSError:
            continue
    return gone


def color_of(pixbuf):
    """
        The colour a picture leaves behind: its strongest hue, or its grey
        @param pixbuf as GdkPixbuf.Pixbuf
        @return str
    """
    small = pixbuf.scale_simple(16, 16, GdkPixbuf.InterpType.BILINEAR)
    (data, stride, step) = (small.get_pixels(), small.get_rowstride(),
                            small.get_n_channels())
    hues = {}
    grey = 0
    for y in range(16):
        for x in range(16):
            i = y * stride + x * step
            (h, l, s) = rgb_to_hls(*[v / 255 for v in data[i:i + 3]])
            weight = s * (1 - abs(2 * l - 1))
            grey += l
            (total, hue, light, strength) = hues.get(int(h * 12),
                                                     (0, 0, 0, 0))
            hues[int(h * 12)] = (total + weight, hue + h * weight,
                                 light + l * weight, strength + s * weight)
    (total, hue, light, strength) = max(hues.values())
    if total < 6:
        value = grey / 256
        color = (value, value, value)
    else:
        color = hls_to_rgb(hue / total, light / total, strength / total)
    return "#%02x%02x%02x" % tuple(int(v * 255) for v in color)
