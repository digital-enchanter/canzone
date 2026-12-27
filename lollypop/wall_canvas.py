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
from gi.repository import Gdk, GObject, Gtk

from math import ceil, exp

from lollypop.wall_library import Tile
from lollypop.wall_theme import (
    GROUND, GROWN, GROW_MS, MOVE_MS, PITCH, REST, TEXT, TEXT2,
    disc, ease, ms, now, rgb, rounded, star, tone, wheel, write)

ROW = 32          # a song in an opened album
LONG_ROW = 46     # a song in a list, with its picture
MOST_ROWS = 40


class WallCanvas(Gtk.DrawingArea):
    """
        The wall: covers with room between them. The one under the mouse
        grows, the one that plays is opened where it hangs and shows its
        songs, and the others make room
    """
    __gsignals__ = {
        # A picture to play; the song to begin with, or 0
        "play": (GObject.SignalFlags.RUN_FIRST, None,
                 (GObject.TYPE_PYOBJECT, int)),
        # A song in a list: its row, and its place in the list
        "play-row": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "pause": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "star": (GObject.SignalFlags.RUN_FIRST, None,
                 (GObject.TYPE_PYOBJECT,)),
        "star-row": (GObject.SignalFlags.RUN_FIRST, None,
                     (GObject.TYPE_PYOBJECT,)),
        "artist": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "menu": (GObject.SignalFlags.RUN_FIRST, None,
                 (GObject.TYPE_PYOBJECT, GObject.TYPE_PYOBJECT)),
        "all-songs": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "pointed": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # Other covers hang here now
        "hung": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, covers, library):
        """
            Init wall
            @param covers as Covers
            @param library as Library
        """
        Gtk.DrawingArea.__init__(self)
        self.__covers = covers
        self.__library = library
        self.__tiles = []
        self.__heads = []
        self.__rows = {}
        self.__opened = None
        self.__closed_by_hand = None
        self.__playing = (0, 0)
        self.__is_playing = False
        self.__hover = None
        self.__spot = None
        self.__spots = []
        self.__pressed = None
        self.__pointer = None
        self.__growing = set()
        self.__moving_until = 0
        self.__tick_id = None
        self.__last_tick = 0
        self.__wanted = None
        self.__list_scroll = 0
        self.__lit = 0
        self.__empty = ""
        self.__all_starred = False
        self.__width = 0
        self.__pitch = self.__wanted_pitch = PITCH
        self.__across = 0
        self.adjustment = Gtk.Adjustment.new(0, 0, 0, 40, 400, 0)
        self.adjustment.connect("value-changed", self.__on_scrolled)
        self.set_can_focus(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.ENTER_NOTIFY_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK |
                        Gdk.EventMask.BUTTON_PRESS_MASK |
                        Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.SCROLL_MASK |
                        Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.connect("draw", self.__on_draw)
        self.connect("size-allocate", self.__on_size_allocate)
        self.connect("motion-notify-event", self.__on_motion)
        self.connect("enter-notify-event", self.__on_motion)
        self.connect("leave-notify-event", self.__on_leave)
        self.connect("button-press-event", self.__on_press)
        self.connect("button-release-event", self.__on_release)
        self.connect("scroll-event", self.__on_scroll)
        self.connect("realize", lambda x: self.__set_sizes())
        self.connect("notify::scale-factor", lambda *x: self.__set_sizes())
        self.__covers.connect("loaded", self.__on_loaded)

    def show_tiles(self, tiles, heads=[], empty="", all_starred=False):
        """
            Show other pictures
            @param tiles as [Tile]
            @param heads as [Tile] => larger ones that come first
            @param empty as str => said when there is nothing to show
            @param all_starred as bool => then a star says nothing at rest
        """
        self.__all_starred = all_starred
        self.__tiles = tiles
        self.__heads = heads
        self.__empty = empty
        self.__opened = self.__closed_by_hand = None
        self.__hover = self.__spot = None
        self.__growing.clear()
        self.__wanted = None
        tile = self.__find_playing()
        if tile is not None:
            self.__open(tile)
        self.__place(False)
        self.adjustment.set_value(0)
        self.queue_draw()
        self.emit("hung")

    def set_playing(self, album_id, track_id, is_playing):
        """
            Say what plays; the wall opens it where it hangs
            @param album_id as int
            @param track_id as int
            @param is_playing as bool
        """
        before = self.__playing
        self.__playing = (album_id or 0, track_id or 0)
        self.__is_playing = is_playing
        if before != self.__playing:
            was = self.__opened
            tile = self.__find_playing()
            if tile is not None and tile is not was and\
                    tile is not self.__closed_by_hand:
                in_sight = was is None or self.__in_sight(was)
                self.__open(tile)
                self.__place(True)
                if in_sight:
                    self.__bring_in_sight(tile)
            elif tile is None and was is not None and\
                    before[0] == was.album_id:
                self.__opened = None
                self.__place(True)
        self.queue_draw()

    def light(self, album_id):
        """
            Mark a cover the line above is pointing at
            @param album_id as int
        """
        if album_id != self.__lit:
            self.__lit = album_id
            self.queue_draw()

    def close_opened(self):
        """
            Put the opened cover back in its place
            @return bool => True if there was one
        """
        if self.__opened is None:
            return False
        self.__closed_by_hand = self.__opened
        self.__opened = None
        self.__place(True)
        return True

    def look_inside(self, tile):
        """
            Open a cover without playing it
            @param tile as Tile
        """
        self.__closed_by_hand = None
        self.__open(tile)
        self.__place(True)
        self.__bring_in_sight(tile)

    def refresh_stars(self):
        """
            A star changed somewhere else: read the opened songs again
        """
        for tile in [self.__opened] + self.__heads:
            if tile is not None and tile.rows is not None and\
                    tile.kind != "list":
                tile.rows = self.__library.rows_for(tile)
        self.queue_draw()

    def set_pitch(self, pitch):
        """
            Hang the covers larger or smaller
            @param pitch as int => from one to the next
        """
        if pitch != self.__wanted_pitch:
            self.__wanted_pitch = max(110, min(420, pitch))
            self.__place(False)

    def scroll_by(self, pages):
        """
            Move the wall
            @param pages as float
        """
        self.__glide(pages * self.get_allocated_height() * 0.9)

    def turn_wheel(self, event):
        """
            Move the wall by the wheel, wherever in the window it turned
            @param event as Gdk.EventScroll
        """
        self.__glide(wheel(event)[1] * self.__pitch * 0.75)

    @property
    def tiles(self):
        """
            The pictures shown, in order
            @return [Tile]
        """
        return self.__tiles

    @property
    def heads(self):
        """
            The larger ones that come first
            @return [Tile]
        """
        return self.__heads

    @property
    def grid(self):
        """
            How the covers hang, for the other shapes
            @return (int, float, float) => across, pitch, scrolled
        """
        return (self.__across or 1, self.__pitch,
                self.adjustment.get_value())

    @property
    def wanted_pitch(self):
        """
            From one cover to the next, as it was asked for
            @return int
        """
        return self.__wanted_pitch

    def open_playing(self):
        """
            Open what plays, if it can be seen
        """
        tile = self.__find_playing()
        if tile is not None and tile is not self.__opened and\
                self.__in_sight(tile):
            self.__closed_by_hand = None
            self.__open(tile)
            self.__place(True)
            self.__bring_in_sight(tile)

    @property
    def opened(self):
        """
            The opened picture
            @return Tile/None
        """
        return self.__opened

    def where(self, wanted):
        """
            Where a part of the wall is, for tests
            @param wanted as str => "opened", "star", "row 2", "tile 5"...
            @return (float, float, float, float)/None
        """
        if wanted.startswith("tile "):
            (x, y, w, h) = self.__tiles[int(wanted[5:])].box
            return (x, y - self.adjustment.get_value(), w, h)
        for (x, y, w, h, tile, spot) in self.__spots:
            if spot == wanted:
                return (x, y - self.adjustment.get_value(), w, h)
        return None

#######################
# PRIVATE: PLACES     #
#######################
    def __set_sizes(self):
        """
            Tell the loader how large the pictures are drawn
        """
        if self.get_window() is not None and self.__width:
            gap = self.__pitch * (1 - REST)
            self.__covers.set_sizes(ceil(self.__pitch * GROWN),
                                    ceil(2 * self.__pitch - gap),
                                    self.get_scale_factor(),
                                    self.get_window())

    def __open(self, tile):
        """
            Make a cover the opened one
            @param tile as Tile
        """
        self.__opened = tile
        self.__list_scroll = 0
        if tile.rows is None:
            tile.rows = self.__library.rows_for(tile)

    def __place(self, moving):
        """
            Give every picture its place; an opened one takes several, right
            where it hung, and the others close the gaps in their order
            @param moving as bool => let them glide there
        """
        if not self.__width:
            return
        across = max(4, round(self.__width / self.__wanted_pitch))
        if across != self.__across:
            moving = False
        self.__across = across
        pitch = self.__pitch = self.__width / across
        gap = pitch * (1 - REST)
        taken = set()
        places = []

        def is_free(column, row, columns, rows):
            return column + columns <= across and not any(
                (c, r) in taken for r in range(row, row + rows)
                for c in range(column, column + columns))

        def take(tile, column, row):
            (columns, rows) = tile.span
            taken.update((c, r) for r in range(row, row + rows)
                         for c in range(column, column + columns))
            places.append((tile, column, row))

        for tile in self.__heads:
            if tile.kind == "list":
                tile.span = (min(6, across - 2), max(2, ceil(
                    (min(len(tile.rows), MOST_ROWS) * LONG_ROW + 60 + gap) /
                    pitch)))
            else:
                tile.span = (2, 2)
            (column, row) = (0, 0)
            while not is_free(column, row, *tile.span):
                column += 1
                if column >= across:
                    (column, row) = (0, row + 1)
            take(tile, column, row)
        opened = self.__opened
        if opened is not None and opened in self.__tiles:
            count = len(opened.rows)
            opened.span = (2, 2) if count == 1 else (4, 2)\
                if count <= 8 else (4, 3)
            left = self.__tiles.index(opened)
            (column, row) = (0, 0)
            while (column, row) in taken or left:
                if (column, row) not in taken:
                    left -= 1
                column += 1
                if column >= across:
                    (column, row) = (0, row + 1)
            column = min(column, across - opened.span[0])
            while not is_free(column, row, *opened.span):
                row += 1
            take(opened, column, row)
        (column, row) = (0, 0)
        for tile in self.__tiles:
            if tile is opened:
                continue
            while (column, row) in taken:
                column += 1
                if column >= across:
                    (column, row) = (0, row + 1)
            tile.span = (1, 1)
            places.append((tile, column, row))
            column += 1
            if column >= across:
                (column, row) = (0, row + 1)
        time = now()
        self.__rows = {}
        bottom = 0
        for (tile, column, row) in places:
            (columns, rows) = tile.span
            box = (column * pitch + gap / 2, row * pitch + gap / 2,
                   columns * pitch - gap, rows * pitch - gap)
            if moving and tile.box is not None and tile.box != box:
                stays = tile.row == row or tile is opened or\
                    tile.box[2] != box[2]
                tile.start = self.__box(tile, time) if stays else None
                tile.since = time
            elif not moving:
                tile.since = 0
            tile.box = box
            tile.row = row
            self.__rows.setdefault(row, []).append(tile)
            bottom = max(bottom, row + rows)
        height = self.get_allocated_height()
        self.adjustment.configure(
            min(self.adjustment.get_value(),
                max(0, bottom * pitch - height)),
            0, max(height, bottom * pitch), pitch / 3, height * 0.9, height)
        if moving:
            self.__moving_until = time + MOVE_MS
            self.__start_ticking()
        self.__set_sizes()
        self.queue_draw()

    def __box(self, tile, time):
        """
            Where a picture is now, on its way
            @param tile as Tile
            @param time as float
            @return (float, float, float, float)
        """
        if tile.start is None or time - tile.since >= MOVE_MS:
            return tile.box
        t = ease((time - tile.since) / MOVE_MS)
        return tuple(a + (b - a) * t for (a, b) in zip(tile.start, tile.box))

    def __find_playing(self):
        """
            Which picture here is the one that plays
            @return Tile/None
        """
        (album_id, track_id) = self.__playing
        if not track_id:
            return None
        for tile in self.__tiles:
            if tile.album_id == album_id and tile.is_music:
                if tile.only is not None:
                    if track_id in tile.only:
                        return tile
                elif tile.kind == "album" or tile.track_id == track_id:
                    return tile
        return None

    def __in_sight(self, tile):
        """
            True if a picture can be seen
            @param tile as Tile
            @return bool
        """
        top = self.adjustment.get_value()
        return tile.box is not None and\
            tile.box[1] + tile.box[3] > top and\
            tile.box[1] < top + self.get_allocated_height()

    def __bring_in_sight(self, tile):
        """
            Glide until a picture can be seen whole
            @param tile as Tile
        """
        gap = self.__pitch * (1 - REST)
        (top, height) = (self.adjustment.get_value(),
                         self.get_allocated_height())
        (first, last) = (tile.box[1] - gap, tile.box[1] + tile.box[3] + gap)
        if first < top or last - first > height:
            self.__glide(first - top)
        elif last > top + height:
            self.__glide(last - top - height)

#######################
# PRIVATE: MOVEMENT   #
#######################
    def __glide(self, distance):
        """
            Move the wall gently
            @param distance as float
        """
        value = self.adjustment.get_value() if self.__wanted is None\
            else self.__wanted
        self.__wanted = max(0, min(value + distance,
                                   self.adjustment.get_upper() -
                                   self.adjustment.get_page_size()))
        self.__start_ticking()

    def __start_ticking(self):
        """
            Follow the screen while something moves
        """
        if self.__tick_id is None:
            self.__last_tick = now()
            self.__tick_id = self.add_tick_callback(self.__on_tick)

    def __on_tick(self, *ignore):
        """
            One picture of the movement
            @return bool
        """
        time = now()
        passed = min(100, time - self.__last_tick)
        self.__last_tick = time
        busy = False
        for tile in list(self.__growing):
            t = (time - tile.grow_since) / GROW_MS
            tile.grow = tile.grow_from + (
                tile.grow_to - tile.grow_from) * ease(t)
            self.__queue_tile(tile)
            if t >= 1:
                tile.grow = tile.grow_to
                self.__growing.discard(tile)
            else:
                busy = True
        if self.__moving_until:
            # Once more after the last step, so that all stand in their place
            self.queue_draw()
            if time > self.__moving_until:
                self.__moving_until = 0
            else:
                busy = True
        if self.__wanted is not None:
            value = self.adjustment.get_value()
            left = self.__wanted - value
            if abs(left) < 0.5:
                self.adjustment.set_value(self.__wanted)
                self.__wanted = None
            else:
                self.adjustment.set_value(
                    value + left * (1 - exp(-passed / 55)))
                busy = True
        if not busy:
            self.__tick_id = None
        return busy

    def __set_grow(self, tile, grow):
        """
            Let a cover grow, or go back to rest
            @param tile as Tile
            @param grow as int
        """
        if tile is not None and tile.grow_to != grow:
            tile.grow_from = tile.grow
            tile.grow_to = grow
            tile.grow_since = now()
            self.__growing.add(tile)
            self.__start_ticking()

    def __queue_tile(self, tile):
        """
            Draw one picture again
            @param tile as Tile
        """
        if tile.box is not None:
            (x, y, w, h) = tile.box
            self.queue_draw_area(int(x - 14), int(
                y - self.adjustment.get_value() - 14), int(w + 28),
                int(h + 28))

#######################
# PRIVATE: DRAWING    #
#######################
    def __on_draw(self, widget, cr):
        """
            Draw what can be seen
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        time = now()
        scale = self.get_scale_factor()
        top = round(self.adjustment.get_value() * scale) / scale
        height = self.get_allocated_height()
        cr.set_source_rgb(*rgb(GROUND))
        cr.paint()
        if not self.__tiles and not self.__heads:
            write(self, cr, self.__empty, 28, 40, self.__width - 56, 16,
                  TEXT2, lines=4)
            return
        cr.translate(0, -top)
        self.__spots = []
        (last, first) = (int((top + height) / self.__pitch) + 1,
                         int(top / self.__pitch) - 1)
        late = []
        self.__covers.in_sight = (last - first + 2) * self.__across
        most = max([t.span[1] for t in self.__heads] + [3])
        for row in range(max(0, first - most), last + 1):
            for tile in self.__rows.get(row, []):
                (x, y, w, h) = self.__box(tile, time)
                if y > top + height + 20 or y + h < top - 20:
                    continue
                if tile is self.__opened or tile.grow > 0:
                    late.append(tile)
                else:
                    self.__draw_tile(cr, tile, time)
        for tile in late:
            self.__draw_tile(cr, tile, time)

    def __draw_tile(self, cr, tile, time):
        """
            Draw one picture
            @param cr as cairo.Context
            @param tile as Tile
            @param time as float
        """
        box = self.__box(tile, time)
        alpha = 1
        if tile.start is None and tile.since:
            alpha = ease((time - tile.since) / MOVE_MS)
        if tile.kind == "list":
            self.__draw_list(cr, tile, box)
        elif tile.kind == "head":
            self.__draw_head(cr, tile, box)
        elif tile is self.__opened:
            self.__draw_opened(cr, tile, box)
        else:
            self.__draw_cover(cr, tile, box, alpha)

    def __draw_picture(self, cr, key, x, y, size, big=False, alpha=1,
                       name="", artists=""):
        """
            Draw a square picture, or what stands in for it
            @param cr as cairo.Context
            @param key as str
            @param x as float
            @param y as float
            @param size as float
            @param big as bool
            @param alpha as float
            @param name as str => written if there is no picture
            @param artists as str
            @return Cover/None
        """
        cover = self.__covers.get(key, big)
        if cover is None and big:
            cover = self.__covers.get(key)
        if cover is None:
            cr.rectangle(x, y, size, size)
            cr.set_source_rgba(*rgb("#1d2025"), alpha)
            cr.fill()
            if self.__covers.is_missing(key) and size > 100:
                (w, h) = write(self, cr, name, x + 14, y + 14, size - 28,
                               15, TEXT, True, alpha, lines=3)
                write(self, cr, artists, x + 14, y + 20 + h, size - 28, 13,
                      TEXT2, False, alpha, lines=2)
            return None
        factor = size / cover.size
        cr.save()
        cr.rectangle(x, y, size, size)
        cr.clip()
        cr.translate(x, y)
        cr.scale(factor, factor)
        cr.set_source_surface(cover.surface, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_GOOD)
        cr.paint_with_alpha(alpha)
        cr.restore()
        return cover

    def __draw_cover(self, cr, tile, box, alpha):
        """
            Draw a cover at rest, or grown under the mouse
            @param cr as cairo.Context
            @param tile as Tile
            @param box as (float, float, float, float)
            @param alpha as float
        """
        (x, y, w, h) = box
        more = w * (GROWN / REST - 1) * tile.grow
        (x, y, size) = (x - more / 2, y - more / 2, w + more)
        self.__draw_picture(cr, tile.key, x, y, size, False, alpha,
                            "" if tile.kind == "artist" else tile.name,
                            tile.artists)
        plays = tile is self.__find_playing_kept()
        if plays or (self.__lit and tile.album_id == self.__lit and
                     tile.is_music):
            cr.rectangle(x - 3, y - 3, size + 6, size + 6)
            cr.set_source_rgba(1, 1, 1, alpha)
            cr.set_line_width(2)
            cr.stroke()
        grown = tile.grow
        is_artist = tile.kind == "artist"
        shade = max(grown, 1 if is_artist else 0) * alpha
        if shade > 0.01:
            tall = min(size, 92)
            pattern = cairo.LinearGradient(0, y + size - tall, 0, y + size)
            pattern.add_color_stop_rgba(0, 0, 0, 0, 0)
            pattern.add_color_stop_rgba(0.6, 0, 0, 0, 0.72 * shade)
            pattern.add_color_stop_rgba(1, 0, 0, 0, 0.88 * shade)
            cr.rectangle(x, y + size - tall, size, tall)
            cr.set_source(pattern)
            cr.fill()
            if is_artist:
                about = "1 song" if tile.count == 1 else\
                    "%d songs" % tile.count
            elif tile.count > 1:
                about = "%d songs, %s" % (tile.count, tile.artists)
            else:
                about = tile.artists
            write(self, cr, tile.name, x + 12, y + size - 45, size - 24, 14,
                  TEXT, True, shade)
            write(self, cr, about, x + 12, y + size - 26, size - 24, 12.5,
                  "#d9dce1", False, shade)
        if is_artist:
            self.__spots.append((x, y, size, size, tile, "artist"))
            return
        self.__spots.append((x, y, size, size, tile, "cover"))
        hot = tile is self.__hover and self.__spot == "star"
        rests = tile.starred and not self.__all_starred
        if grown > 0.01 or rests:
            seen = (1 if rests else grown) * alpha
            disc(cr, x + 24, y + 24, 17, seen * (1 if grown > 0.01 else 0.8))
            star(cr, x + 14, y + 13.5, 20, tile.starred or hot, "#ffffff",
                 seen * (0.6 if hot and not tile.starred else 1))
        self.__spots.append((x, y, 48, 48, tile, "star"))
        if tile.count > 1:
            if grown > 0.01:
                disc(cr, x + size - 24, y + 24, 17, grown * alpha)
                cr.set_source_rgba(1, 1, 1, grown * alpha)
                cr.set_line_width(1.7)
                for (i, long) in enumerate((14, 14, 9)):
                    cr.move_to(x + size - 31, y + 19 + 5 * i)
                    cr.rel_line_to(long, 0)
                    cr.stroke()
            self.__spots.append((x + size - 48, y, 48, 48, tile, "look"))

    def __draw_opened(self, cr, tile, box):
        """
            Draw the opened cover with its songs
            @param cr as cairo.Context
            @param tile as Tile
            @param box as (float, float, float, float)
        """
        (x, y, w, h) = box
        side = 2 * self.__pitch * (1 - (1 - REST) / 2)
        side = min(w, h, 2 * self.__pitch - self.__pitch * (1 - REST))
        cover = self.__covers.get(tile.key)
        ground = tone(cover.color, 0.17, 0.38) if cover else rgb("#23262b")
        cr.save()
        cr.rectangle(x, y, w, h)
        cr.clip()
        cr.rectangle(x, y, w, h)
        cr.set_source_rgb(*ground)
        cr.fill()
        self.__draw_picture(cr, tile.key, x, y, side, True, 1, tile.name,
                            tile.artists)
        plays = tile is self.__find_playing_kept()
        about = tile.artists + (", %s" % tile.year if tile.year and
                                tile.count > 1 else "")
        self.__spots.append((x, y, w, h, tile, "opened"))
        self.__spots.append((x, y, side, side, tile, "cover"))
        if len(tile.rows) == 1:
            pattern = cairo.LinearGradient(0, y + h - 140, 0, y + h)
            pattern.add_color_stop_rgba(0, 0, 0, 0, 0)
            pattern.add_color_stop_rgba(0.6, 0, 0, 0, 0.7)
            pattern.add_color_stop_rgba(1, 0, 0, 0, 0.86)
            cr.rectangle(x, y + h - 140, w, 140)
            cr.set_source(pattern)
            cr.fill()
            write(self, cr, tile.rows[0].name, x + 22, y + h - 70, w - 44,
                  21, TEXT, True)
            write(self, cr, about, x + 22, y + h - 40, w - 44, 14,
                  "#e3e6ea")
            self.__draw_big_star(cr, tile, x, y)
        else:
            self.__draw_songs(cr, tile, x, y, w, h, side, about, plays)
            self.__draw_big_star(cr, tile, x, y)
        hot = tile is self.__hover
        if hot:
            on = self.__spot == "close"
            (cx, cy) = (x + side - 30, y + 30)
            disc(cr, cx, cy, 20, 1)
            cr.set_source_rgba(1, 1, 1, 1 if on else 0.8)
            cr.set_line_width(1.7)
            for d in (1, -1):
                cr.move_to(cx - 5, cy - 5 * d)
                cr.line_to(cx + 5, cy + 5 * d)
                cr.stroke()
        self.__spots.append((x + side - 58, y, 58, 58, tile, "close"))
        if hot and self.__spot == "cover" or not self.__is_playing and plays:
            (cx, cy) = (x + side / 2, y + side / 2)
            disc(cr, cx, cy, 38, 0.95)
            cr.set_source_rgb(1, 1, 1)
            if plays and self.__is_playing:
                for d in (-9, 4):
                    cr.rectangle(cx + d, cy - 14, 6, 28)
                    cr.fill()
            else:
                cr.move_to(cx - 9, cy - 15)
                cr.line_to(cx + 17, cy)
                cr.line_to(cx - 9, cy + 15)
                cr.close_path()
                cr.fill()
        cr.restore()

    def __draw_big_star(self, cr, tile, x, y):
        """
            The star of the opened cover
            @param cr as cairo.Context
            @param tile as Tile
            @param x as float
            @param y as float
        """
        hot = tile is self.__hover and self.__spot == "star"
        if tile is self.__hover or tile.starred:
            disc(cr, x + 30, y + 30, 20, 1)
            star(cr, x + 18, y + 17.5, 24, tile.starred or hot, "#ffffff",
                 0.6 if hot and not tile.starred else 1)
        self.__spots.append((x, y, 58, 58, tile, "star"))

    def __draw_songs(self, cr, tile, x, y, w, h, side, about, plays):
        """
            The songs of the opened cover
            @param cr as cairo.Context
            @param tile as Tile
            @param x as float
            @param y as float
            @param w as float
            @param h as float
            @param side as float => of the picture
            @param about as str
            @param plays as bool
        """
        left = x + side
        wide = w - side
        top = y + 12
        if h > side + 10:
            (tw, th) = write(self, cr, tile.name, x + 20, y + side + 16,
                             side - 40, 20, TEXT, True, lines=2)
            write(self, cr, about, x + 20, y + side + 22 + th, side - 40, 14,
                  "#d9dce1")
        else:
            (tw, th) = write(self, cr, tile.name, left + 20, y + 18,
                             wide - 76, 20, TEXT, True, lines=2)
            write(self, cr, about, left + 20, y + 22 + th, wide - 60, 14,
                  "#d9dce1")
            top = y + 54 + th
        room = y + h - 12 - top
        most = max(0, len(tile.rows) * ROW - room)
        self.__list_scroll = max(0, min(self.__list_scroll, most))
        cr.save()
        cr.rectangle(left, top, wide, room)
        cr.clip()
        for (i, row) in enumerate(tile.rows):
            line = top + i * ROW - self.__list_scroll
            if line > top + room or line + ROW < top:
                continue
            spot = "row %d" % i
            on = plays and row.track_id == self.__playing[1]
            pointed = tile is self.__hover and self.__spot in (
                spot, "rowstar %d" % i)
            if on or pointed:
                rounded(cr, left + 10, line + 1, wide - 20, ROW - 2, 4)
                cr.set_source_rgba(1, 1, 1, 1 if on else 0.1)
                cr.fill()
            (dark, soft) = ("#101113", "#3a3f47") if on else (
                "#eceff2", "#c9ced6")
            write(self, cr, str(i + 1), left + 20, line + 7.5, 24, 13, soft)
            write(self, cr, row.name, left + 48, line + 7, wide - 158, 14,
                  dark, on)
            write(self, cr, ms(row.duration), left + wide - 78, line + 7.5,
                  56, 13, soft, right=True)
            hot = tile is self.__hover and self.__spot == "rowstar %d" % i
            if row.starred or pointed:
                star(cr, left + wide - 106, line + 7, 17,
                     row.starred or hot, dark,
                     0.6 if hot and not row.starred else 1)
            if top - ROW / 2 < line < top + room - ROW / 2:
                self.__spots.append((left + 10, line, wide - 20, ROW, tile,
                                     spot))
                self.__spots.append((left + wide - 116, line, 38, ROW, tile,
                                     "rowstar %d" % i))
        cr.restore()
        if most:
            tall = max(24, room * room / (len(tile.rows) * ROW))
            rounded(cr, left + wide - 6, top + (room - tall) *
                    self.__list_scroll / most, 3, tall, 1.5)
            cr.set_source_rgba(1, 1, 1, 0.35)
            cr.fill()

    def __draw_head(self, cr, tile, box):
        """
            Draw an artist's portrait at the head of their page
            @param cr as cairo.Context
            @param tile as Tile
            @param box as (float, float, float, float)
        """
        (x, y, w, h) = box
        self.__draw_picture(cr, tile.key, x, y, w, True)
        pattern = cairo.LinearGradient(0, y + h - 150, 0, y + h)
        pattern.add_color_stop_rgba(0, 0, 0, 0, 0)
        pattern.add_color_stop_rgba(1, 0, 0, 0, 0.88)
        cr.rectangle(x, y + h - 150, w, 150)
        cr.set_source(pattern)
        cr.fill()
        (tw, th) = write(self, cr, tile.name, x + 22, y + h - 78, w - 44, 27)
        write(self, cr, "1 song" if tile.count == 1 else
              "%d songs" % tile.count, x + 22, y + h - 38, w - 44, 14,
              "#e3e6ea")

    def __draw_list(self, cr, tile, box):
        """
            Draw songs with their pictures
            @param cr as cairo.Context
            @param tile as Tile
            @param box as (float, float, float, float)
        """
        (x, y, w, h) = box
        cr.rectangle(x, y, w, h)
        cr.set_source_rgb(*rgb("#17191d"))
        cr.fill()
        top = self.adjustment.get_value()
        height = self.get_allocated_height()
        for (i, row) in enumerate(tile.rows[:MOST_ROWS]):
            line = y + 14 + i * LONG_ROW
            if line + LONG_ROW < top or line > top + height:
                continue
            spot = "row %d" % i
            on = row.track_id == self.__playing[1]
            pointed = tile is self.__hover and self.__spot in (
                spot, "rowstar %d" % i)
            if on or pointed:
                rounded(cr, x + 8, line, w - 16, LONG_ROW - 2, 4)
                cr.set_source_rgba(1, 1, 1, 1 if on else 0.08)
                cr.fill()
            (dark, soft) = ("#101113", "#3a3f47") if on else (TEXT, TEXT2)
            cover = self.__covers.get(row.key)
            if cover is not None:
                wide = cover.thumb_size
                cr.save()
                cr.translate(x + 16, line + 4)
                cr.scale(36 / wide, 36 / wide)
                cr.set_source_surface(cover.thumb, 0, 0)
                cr.paint()
                cr.restore()
            else:
                cr.rectangle(x + 16, line + 4, 36, 36)
                cr.set_source_rgb(*rgb("#2a2d33"))
                cr.fill()
            inner = w - 64 - 130
            write(self, cr, row.name, x + 64, line + 13, inner * 0.54, 14,
                  dark, on)
            write(self, cr, ", ".join(v for v in (row.artists, row.album)
                                      if v), x + 76 + inner * 0.54,
                  line + 14, inner * 0.46 - 12, 13, soft)
            write(self, cr, ms(row.duration), x + w - 80, line + 14, 56, 13,
                  soft, right=True)
            hot = tile is self.__hover and self.__spot == "rowstar %d" % i
            if row.starred or pointed:
                star(cr, x + w - 112, line + 13, 18, row.starred or hot,
                     dark, 0.6 if hot and not row.starred else 1)
            self.__spots.append((x + 8, line, w - 16, LONG_ROW, tile, spot))
            self.__spots.append((x + w - 122, line, 40, LONG_ROW, tile,
                                 "rowstar %d" % i))
        if len(tile.rows) > MOST_ROWS:
            line = y + 20 + MOST_ROWS * LONG_ROW
            write(self, cr, "All %d songs" % len(tile.rows), x + 20, line,
                  w - 40, 14, TEXT, tile is self.__hover and
                  self.__spot == "all")
            self.__spots.append((x + 8, line - 8, w - 16, 36, tile, "all"))

    def __find_playing_kept(self):
        """
            The playing picture, found once a drawing at most
            @return Tile/None
        """
        key = (self.__playing, id(self.__tiles), len(self.__tiles))
        if getattr(self, "_found_key", None) != key:
            self._found_key = key
            self._found = self.__find_playing()
        return self._found

#######################
# PRIVATE: THE MOUSE  #
#######################
    def __at(self, x, y):
        """
            What is under a point
            @param x as float
            @param y as float
            @return (Tile, str)
        """
        y += self.adjustment.get_value()
        for (sx, sy, w, h, tile, spot) in reversed(self.__spots):
            if sx <= x < sx + w and sy <= y < sy + h:
                return (tile, spot)
        return (None, None)

    def __point(self, tile, spot):
        """
            Another thing is under the mouse
            @param tile as Tile
            @param spot as str
        """
        if (tile, spot) == (self.__hover, self.__spot):
            return
        (before, self.__hover, self.__spot) = (self.__hover, tile, spot)
        if before is not tile:
            for (t, grow) in ((before, 0), (tile, 1)):
                if t is not None and t.span == (1, 1):
                    self.__set_grow(t, grow)
            self.emit("pointed", tile.album_id if tile is not None and
                      tile.is_music else 0)
        for t in (before, tile):
            if t is not None:
                self.__queue_tile(t)
        window = self.get_window()
        if window is not None:
            window.set_cursor(Gdk.Cursor.new_from_name(
                self.get_display(), "pointer") if spot not in (
                    None, "opened") else None)

    def __on_motion(self, widget, event):
        self.__pointer = (event.x, event.y)
        self.__point(*self.__at(event.x, event.y))

    def __on_leave(self, widget, event):
        if event.detail != Gdk.NotifyType.INFERIOR:
            self.__pointer = None
            self.__point(None, None)

    def __on_press(self, widget, event):
        self.grab_focus()
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        (tile, spot) = self.__at(event.x, event.y)
        if event.button == 3 and tile is not None:
            row = None
            if spot and spot.startswith("row"):
                row = tile.rows[int(spot.split()[1])]
            self.emit("menu", tile, row)
        elif event.button == 1:
            self.__pressed = (tile, spot)
        else:
            return False
        return True

    def __on_release(self, widget, event):
        if event.button != 1 or self.__pressed is None:
            return False
        (tile, spot) = self.__at(event.x, event.y)
        pressed = self.__pressed
        self.__pressed = None
        if tile is None or pressed != (tile, spot):
            return True
        if spot == "star":
            self.emit("star", tile)
        elif spot == "look":
            self.look_inside(tile)
        elif spot == "close":
            self.close_opened()
        elif spot == "artist":
            self.emit("artist", tile.name)
        elif spot == "all":
            self.emit("all-songs")
        elif spot.startswith("rowstar"):
            self.emit("star-row", tile.rows[int(spot.split()[1])])
            if tile.count == 1:
                tile.starred = tile.rows[0].starred
        elif spot.startswith("row") and tile.kind == "list":
            self.emit("play-row", int(spot.split()[1]))
        elif spot.startswith("row"):
            self.emit("play", tile,
                      tile.rows[int(spot.split()[1])].track_id)
        elif spot == "cover":
            if tile is self.__find_playing():
                if tile is self.__opened:
                    self.emit("pause")
                else:
                    self.look_inside(tile)
            else:
                self.__closed_by_hand = None
                self.__open(tile)
                self.__place(True)
                self.__bring_in_sight(tile)
                self.emit("play", tile, 0)
        self.queue_draw()
        return True

    def __on_scroll(self, widget, event):
        if event.state & Gdk.ModifierType.CONTROL_MASK:
            return False
        (dx, dy, fingers) = wheel(event)
        tile = self.__opened
        if tile is not None and tile is self.__hover and self.__spot and\
                self.__spot.startswith("row"):
            before = self.__list_scroll
            self.__list_scroll += dy * ROW * 2
            self.__draw_check(tile)
            if self.__list_scroll != before:
                self.__queue_tile(tile)
                return True
        self.turn_wheel(event)
        return True

    def __draw_check(self, tile):
        """
            Keep the scrolled songs within their list
            @param tile as Tile
        """
        (x, y, w, h) = tile.box
        side = 2 * self.__pitch - self.__pitch * (1 - REST)
        room = h - 24 if h > side + 10 else h - 100
        self.__list_scroll = max(0, min(
            self.__list_scroll, max(0, len(tile.rows) * ROW - room)))

    def __on_scrolled(self, adjustment):
        self.queue_draw()
        if self.__pointer is not None and self.__wanted is None:
            self.__point(*self.__at(*self.__pointer))

    def __on_size_allocate(self, widget, allocation):
        if allocation.width == self.__width and\
                self.adjustment.get_page_size() == allocation.height:
            return
        opened = self.__opened
        keep = opened is not None and opened.box is not None and (
            self.__wanted is not None or self.__in_sight(opened))
        self.__width = allocation.width
        self.__wanted = None
        self.__place(False)
        if keep:
            # Another size, other places: stay with the opened cover
            self.__bring_in_sight(opened)
            if self.__wanted is not None:
                self.adjustment.set_value(self.__wanted)
                self.__wanted = None

    def __on_loaded(self, covers, key):
        """
            A picture arrived: draw it if it can be seen
            @param covers as Covers
            @param key as str
        """
        if not self.get_mapped():
            return
        (top, height) = (self.adjustment.get_value(),
                         self.get_allocated_height())
        (first, last) = (int(top / self.__pitch) - 3,
                         int((top + height) / self.__pitch) + 1)
        for row in range(max(0, first), last + 1):
            for tile in self.__rows.get(row, []):
                if tile.kind != "list" and tile.key == key:
                    self.__queue_tile(tile)
        for tile in self.__heads:
            if tile.kind == "list" and any(row.key == key for row in
                                           tile.rows[:MOST_ROWS]):
                self.__queue_tile(tile)


def make_list(rows):
    """
        A list of songs as one large tile
        @param rows as [Row]
        @return Tile
    """
    tile = Tile("list", count=len(rows))
    tile.rows = rows
    return tile
