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

from collections import OrderedDict
from math import ceil, exp

from PIL import Image

from lollypop.wall_letters import needs, paint
from lollypop.wall_accent import MAKER, accent
from lollypop.wall_library import Tile
from lollypop.wall_theme import (
    GROWN, GROW_MS, MOVE_MS, PITCH, REST, TEXT, TEXT2,
    disc, ease, fitting, icon, ms, now, rgb, rounded, star, tone, wheel,
    write)

ROW = 32          # a song in an opened album
LONG_ROW = 46     # a song in a list, with its picture
MOST_ROWS = 40
THIN = 0.3        # how wide a letter is, of a cover
PULL = 8          # so far with the button held, and it is no click any more
(LEAST_PITCH, WHOLE_PITCH) = (110, 280)     # when all must be seen at once
SHELF = 1024      # places counted for each shelf, a quarter of them on the
                  # left, where covers go that were moved out of sight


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
        # A letter between the covers was pressed
        "mark": (GObject.SignalFlags.RUN_FIRST, None,
                 (GObject.TYPE_PYOBJECT,)),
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
        # On shelves each letter has a row of its own that runs sideways
        self.__shelved = False
        self.__whole = False
        self.__shifts = {}
        self.__slides = {}
        self.__ends = {}
        self.__marks = OrderedDict()
        self.__seen_marks = set()
        self.__small = {}
        self.__shelf_under = None
        # A shelf that is being pulled: which, where the mouse was last, when,
        # how fast, and whether it is more than a click by now
        self.__pull = None
        self.__late = {}
        self.letters = "divider"
        # As large as a cover, or a thin strip; on shelves always thin
        self.square = False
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
        accent.connect("changed", lambda x: self.queue_draw())

    def show_tiles(self, tiles, heads=[], empty="", all_starred=False,
                   shelved=False, whole=False):
        """
            Show other pictures
            @param tiles as [Tile]
            @param heads as [Tile] => larger ones that come first
            @param empty as str => said when there is nothing to show
            @param all_starred as bool => then a star says nothing at rest
            @param shelved as bool => a row for each mark among the tiles
            @param whole as bool => so large that all can be seen at once
        """
        self.__whole = whole
        self.__all_starred = all_starred
        self.__shelved = shelved and any(t.kind == "mark" for t in tiles)
        self.__shifts.clear()
        self.__slides.clear()
        self.__late.clear()
        self.__pull = None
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
        (dx, dy, fingers) = wheel(event)
        if self.__shelved and (abs(dx) > abs(dy) or
                               event.state & Gdk.ModifierType.SHIFT_MASK):
            shelf = self.__shelf_at(event.y)
            if shelf is not None:
                self.slide(shelf, (dx or dy) * self.__pitch * 0.75)
                return
        self.__glide(dy * self.__pitch * 0.75)

    def slide(self, shelf, distance):
        """
            Move one shelf sideways
            @param shelf as Tile => its mark
            @param distance as float
        """
        wanted = self.__slides.get(shelf.name, self.__shifts.get(
            shelf.name, 0)) + distance
        self.__slides[shelf.name] = max(0, min(wanted, max(
            0, self.__ends.get(shelf.name, 0) - self.__width)))
        self.__start_ticking()

    @property
    def shifts(self):
        """
            How far each shelf was moved
            @return {str: float}
        """
        return {**self.__shifts, **self.__slides}

    @shifts.setter
    def shifts(self, shifts):
        """
            Move the shelves at once
            @param shifts as {str: float}
        """
        if self.__shelved and shifts:
            self.__shifts = {name: max(0, min(shift, self.__ends.get(
                name, 0) - self.__width)) for (name, shift) in shifts.items()}
            self.__place(False)

    def go_to(self, tile):
        """
            Bring a picture to the upper part of the wall
            @param tile as Tile
        """
        if tile.box is not None:
            top = self.adjustment.get_value()
            self.__glide(tile.box[1] - self.__pitch * (
                0.06 if tile.kind == "mark" else 0.6) - top)
            if self.__shelved and tile.shelf not in (None, tile):
                self.slide(tile.shelf, tile.box[0] - self.__width * 0.4)

    def stand_at(self, tile):
        """
            Be where this picture hangs, at once and with it in the middle:
            somebody comes back from another shape
            @param tile as Tile
        """
        if tile.box is None:
            return
        (x, y, wide, high) = tile.box
        a = self.adjustment
        self.__wanted = None
        a.set_value(max(0, min(y + high / 2 - a.get_page_size() / 2,
                               a.get_upper() - a.get_page_size())))
        shelf = tile.shelf
        if self.__shelved and shelf not in (None, tile) and not (
                self.__pitch * 0.4 < x < self.__width - wide):
            self.__slides.pop(shelf.name, None)
            shift = self.__shifts.get(shelf.name, 0)
            self.__shift(shelf.name, max(0, min(
                shift + x + wide / 2 - self.__width / 2,
                self.__ends.get(shelf.name, 0) - self.__width)) - shift)

    def __shelf_at(self, y):
        """
            Whose shelf is at this height
            @param y as float
            @return Tile/None
        """
        y += self.adjustment.get_value()
        found = None
        for tile in self.__tiles:
            if tile.kind == "mark" and tile.box is not None and\
                    tile.box[1] - self.__pitch * 0.07 <= y:
                found = tile
        return found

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
            How the covers hang, for the other shapes. A narrow letter
            hangs at the right side of its place
            @return (int, float, float, float) => across, pitch, scrolled,
                    and px from the left to the first
        """
        if self.__shelved:
            return (SHELF, self.__pitch, self.adjustment.get_value(),
                    -SHELF / 4 * self.__pitch)
        return (self.__across or 1, self.__pitch,
                self.adjustment.get_value(), 0)

    @property
    def numbers(self):
        """
            Where in this grid each picture hangs, counted row by row
            @return [float]
        """
        pitch = self.__pitch
        if not self.__width or any(t.box is None for t in self.__tiles):
            return list(range(len(self.__tiles)))
        if not self.__shelved:
            return [t.row * self.__across + int(t.box[0] // pitch)
                    for t in self.__tiles]
        # Of each its right side, which a letter and a cover have in common
        return [t.row * SHELF + max(0, min(SHELF - 2, SHELF / 4 - 1 + (
                t.box[0] + t.box[2]) / pitch + (1 - REST) / 2))
                for t in self.__tiles]

    @property
    def is_shelved(self):
        """
            True if each letter has a row of its own
            @return bool
        """
        return self.__shelved

    @property
    def in_sight(self):
        """
            Which pictures can be seen
            @return [int]
        """
        return [i for (i, t) in enumerate(self.__tiles) if t.box and
                self.__in_sight(t) and t.box[0] < self.__width and
                t.box[0] + t.box[2] > 0]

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
        if self.__whole:
            across = max(4, ceil(self.__width / WHOLE_PITCH))
            while self.__width / across > LEAST_PITCH and ceil(
                    len(self.__tiles) / across) * self.__width / across >\
                    self.get_allocated_height():
                across += 1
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
        thin = pitch * REST * THIN
        if self.__shelved:
            places = self.__shelve(pitch, gap, thin)
        for tile in self.__tiles:
            if self.__shelved:
                break
            tile.shelf = None
            if tile is opened:
                continue
            # No strip hangs at a row's end, away from its covers. A square
            # hangs anywhere: a hole beside it would look like a mistake
            narrow = tile.kind == "mark" and not self.__whole and\
                not self.square
            while (column, row) in taken or narrow and column == across - 1:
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
            if self.__shelved:
                # column is px here; an opened one takes no more than the
                # room beside the letter
                box = (column, box[1], thin if tile.kind == "mark" else
                       min(box[2], self.__width - thin - 2 * gap), box[3])
            elif tile.kind == "mark" and not self.__whole and\
                    not self.square:
                # As narrow as on a shelf, beside its first cover; the rest
                # of the place is left to the ground
                box = (box[0] + box[2] - thin, box[1], thin, box[3])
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

    def __shelve(self, pitch, gap, thin):
        """
            A row for each mark, its covers beside it as far as they go
            @param pitch as float
            @param gap as float
            @param thin as float => how wide a mark is
            @return [(Tile, float, int)] => tile, px from the left, row
        """
        places = []
        (shelf, row, x, high) = (None, -1, 0, 1)
        for tile in self.__tiles:
            tile.span = (1, 1)
            if tile.kind == "mark":
                row += high if shelf is not None else 1
                (shelf, x, high) = (tile, gap * 1.5 + thin, 1)
                tile.shelf = tile
                places.append((tile, gap / 2, row))
                continue
            tile.shelf = shelf
            if tile is self.__opened:
                count = len(tile.rows)
                tile.span = (2, 2) if count == 1 else (4, 2)\
                    if count <= 8 else (4, 3)
                high = tile.span[1]
                shelf.span = (1, high)
            places.append((tile, x - self.__shifts.get(shelf.name, 0), row))
            x += min(tile.span[0] * pitch, self.__width - thin - gap)
            self.__ends[shelf.name] = x
        return places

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
        if self.__shelved and tile.shelf not in (None, tile):
            # Its shelf goes along, so that its songs can be seen
            left = self.__pitch * REST * THIN + 1.5 * gap
            (first, last) = (tile.box[0] - left,
                             tile.box[0] + tile.box[2] + gap / 2 -
                             self.__width)
            if last > 0:
                self.slide(tile.shelf, min(last, first))
            elif first < 0:
                self.slide(tile.shelf, first)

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
        for (name, wanted) in list(self.__slides.items()):
            shift = self.__shifts.get(name, 0)
            step = wanted - shift
            if abs(step) < 0.5:
                del self.__slides[name]
                self.__late.pop(name, None)
            else:
                step *= 1 - exp(-passed / self.__late.get(name, 55))
                busy = True
            self.__shift(name, step)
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
        if not self.__tiles and not self.__heads:
            write(self, cr, self.__empty, 28, 40, self.__width - 56, 16,
                  TEXT2, lines=4)
            return
        cr.translate(0, -top)
        self.__spots = []
        if len(self.__seen_marks) > 600:
            self.__seen_marks.clear()
        (last, first) = (int((top + height) / self.__pitch) + 1,
                         int(top / self.__pitch) - 1)
        (late, marks) = ([], [])
        self.__covers.in_sight = (last - first + 2) * self.__across
        most = max([t.span[1] for t in self.__heads] + [3])
        cr.save()
        if self.__shelved:
            # What runs sideways goes behind its letter
            gap = self.__pitch * (1 - REST)
            edge = gap * 0.8 + self.__pitch * REST * THIN
            cr.rectangle(edge, top, self.__width - edge, height)
            cr.clip()
        for row in range(max(0, first - most), last + 1):
            for tile in self.__rows.get(row, []):
                (x, y, w, h) = self.__box(tile, time)
                if y > top + height + 20 or y + h < top - 20 or\
                        x > self.__width + 20 or x + w < -20:
                    continue
                if self.__shelved and tile.kind == "mark":
                    marks.append(tile)
                elif tile is self.__opened or tile.grow > 0:
                    late.append(tile)
                else:
                    self.__draw_tile(cr, tile, time)
        for tile in late:
            self.__draw_tile(cr, tile, time)
        cr.restore()
        for tile in marks:
            self.__draw_tile(cr, tile, time)
        if self.__shelved and self.__pointer is not None:
            self.__shelf_under = self.__shelf_at(self.__pointer[1])
            if self.__shelf_under in marks:
                self.__draw_arrows(cr, self.__shelf_under)

    def __draw_arrows(self, cr, shelf):
        """
            Two buttons on the shelf under the mouse, if there is more of it
            than can be seen
            @param cr as cairo.Context
            @param shelf as Tile => its mark
        """
        shift = self.shifts.get(shelf.name, 0)
        (x, y, w, h) = shelf.box
        y += self.__pitch * REST / 2
        for (spot, name, at, is_seen) in (
                ("back", "backward", 3 * x + w + 24, shift > 1),
                # Clear of the tool that comes with the mouse
                ("on", "forward", self.__width - 102, shift < self.__ends.get(
                    shelf.name, 0) - self.__width - 1)):
            if not is_seen:
                continue
            here = self.__hover is shelf and self.__spot == spot
            disc(cr, at, y, 24, 1.4 if here else 1.1)
            cr.set_source_surface(icon(
                name, 22, TEXT if here else "#c9cdd4",
                self.get_scale_factor(), self.get_window()), at - 11, y - 11)
            cr.paint()
            self.__spots.append((at - 26, y - 26, 52, 52, shelf, spot))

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
        elif tile.kind == "mark":
            self.__draw_mark(cr, tile, box)
        elif tile is self.__opened:
            self.__draw_opened(cr, tile, box)
        else:
            self.__draw_cover(cr, tile, box, alpha)

    def __draw_mark(self, cr, tile, box):
        """
            Draw a letter or a month, made of the covers behind it
            @param cr as cairo.Context
            @param tile as Tile
            @param box as (float, float, float, float)
        """
        (x, y, w, h) = box
        scale = self.get_scale_factor()
        (pw, ph) = (max(4, round(w * scale)), max(4, round(h * scale)))
        # A few pictures, or many colours; what was seen once is remembered,
        # so that the letters never push the covers out of the loader's room
        known = []
        for key in tile.behind[:needs(self.letters)]:
            if key not in self.__small:
                cover = self.__covers.get(key)
                if cover is None:
                    continue
                if len(self.__small) > 1500:
                    self.__small.clear()
                self.__small[key] = (as_rgb(cover.color), as_image(cover))
            known.append(self.__small[key])
        name = (tile.name, tile.count, pw, ph, self.letters)
        kept = self.__marks.get(name)
        # Painted again when more of its covers are known
        if kept is None or kept[0] < len(known):
            image = paint(tile.name, tile.count, pw, ph, self.letters,
                          [c for (c, i) in known], [i for (c, i) in known])
            # As many as can be seen, and some more: the oldest goes
            while len(self.__marks) > max(90, 2 * len(self.__seen_marks)):
                self.__marks.popitem(last=False)
            kept = self.__marks[name] = (len(known), as_surface(image, scale))
        self.__marks.move_to_end(name)
        self.__seen_marks.add(name)
        cr.set_source_surface(kept[1], round(x * scale) / scale,
                              round(y * scale) / scale)
        cr.paint()
        self.__spots.append((x, y, w, h, tile, "mark"))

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
            # Grey while it is on its way. If there is none, grey too, or
            # for whoever chose it a shade of the desktop's colour, and then
            # the name is the cover, as large as one. A long name is written
            # smaller, down to the grey tile's size, until it is whole
            missing = self.__covers.is_missing(key)
            cr.rectangle(x, y, size, size)
            cr.set_source_rgba(*(accent.tile(name or key[1:], "#1d2025")
                                 if missing else rgb("#1d2025")), alpha)
            cr.fill()
            if missing and size > 100 and accent.is_chosen:
                large = fitting(self, name, size - 28, max(15, size / 8),
                                15, 3)
                (w, h) = write(self, cr, name, x + 14, y + 12, size - 28,
                               large, TEXT, True, alpha, lines=3)
                write(self, cr, artists, x + 14, y + 18 + h, size - 28,
                      min(large, max(13, size / 13)), MAKER, False, alpha,
                      lines=2)
            elif missing and size > 100:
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
        ground = tone(cover.color, 0.17, 0.38) if cover else accent.shade(
            tile.name, 0.17, 0.42, "#23262b", ("#c9ced6",)) if\
            self.__covers.is_missing(tile.key) else rgb("#23262b")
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
                cr.set_source_rgb(*(accent.tile(row.record, "#2a2d33")
                                    if self.__covers.is_missing(row.key)
                                    else rgb("#2a2d33")))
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

    def __shift(self, name, step):
        """
            Move the covers of one shelf; its letter stays
            @param name as str => its letter
            @param step as float => px
        """
        self.__shifts[name] = self.__shifts.get(name, 0) + step
        for tile in self.__tiles:
            if tile.shelf is not None and tile.shelf is not tile and\
                    tile.shelf.name == name and tile.box is not None:
                tile.box = (tile.box[0] - step,) + tile.box[1:]
        self.queue_draw()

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
        # What slid behind the letters of the shelves can't be touched there
        behind = self.__shelved and x < self.__pitch * (
            (1 - REST) * 0.8 + REST * THIN)
        y += self.adjustment.get_value()
        for (sx, sy, w, h, tile, spot) in reversed(self.__spots):
            if sx <= x < sx + w and sy <= y < sy + h and (
                    not behind or tile.kind == "mark"):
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

    def __is_pulled(self, event):
        """
            With the button held a shelf goes along with the mouse
            @param event as Gdk.EventMotion
            @return bool
        """
        if self.__pull is None:
            return False
        (shelf, x, since, speed, going) = self.__pull
        if not event.state & Gdk.ModifierType.BUTTON1_MASK:
            self.__pull = None
            return False
        if not going:
            if abs(event.x - x) < PULL:
                return False
            # No click any more, and nothing under the mouse
            self.__pressed = None
            self.__slides.pop(shelf.name, None)
            self.__point(None, None)
            self.get_window().set_cursor(Gdk.Cursor.new_from_name(
                self.get_display(), "grabbing"))
            self.__pull = (shelf, event.x, event.time, 0, True)
            return True
        shift = self.__shifts.get(shelf.name, 0)
        most = max(0, self.__ends.get(shelf.name, 0) - self.__width)
        step = x - event.x
        self.__shift(shelf.name, max(0, min(most, shift + step)) - shift)
        self.__pull = (shelf, event.x, event.time, speed * 0.5 + step / max(
            1, event.time - since) * 0.5, True)
        return True

    def __on_motion(self, widget, event):
        self.__pointer = (event.x, event.y)
        if event.type == Gdk.EventType.MOTION_NOTIFY and\
                self.__is_pulled(event):
            return
        if self.__shelved and\
                self.__shelf_at(event.y) is not self.__shelf_under:
            self.queue_draw()
        self.__point(*self.__at(event.x, event.y))

    def __on_leave(self, widget, event):
        if event.detail != Gdk.NotifyType.INFERIOR:
            self.__pointer = self.__shelf_under = None
            self.__point(None, None)
            if self.__shelved:
                self.queue_draw()

    def __on_press(self, widget, event):
        self.grab_focus()
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        (tile, spot) = self.__at(event.x, event.y)
        if event.button == 3 and tile is not None:
            if tile.kind == "mark":
                return True
            row = None
            if spot and spot.startswith("row"):
                row = tile.rows[int(spot.split()[1])]
            self.emit("menu", tile, row)
        elif event.button == 1:
            self.__pressed = (tile, spot)
            shelf = self.__shelf_at(event.y) if self.__shelved else None
            self.__pull = (shelf, event.x, event.time, 0, False) if\
                shelf is not None else None
        else:
            return False
        return True

    def __on_release(self, widget, event):
        (pull, self.__pull) = (self.__pull, None)
        if event.button == 1 and pull is not None and pull[4]:
            (shelf, x, since, speed, going) = pull
            if event.time - since < 80 and abs(speed) > 0.1:
                # Let go while it moves, it runs on by itself
                self.__late[shelf.name] = 240
                self.slide(shelf, speed * 240)
            self.__point(*self.__at(event.x, event.y))
            if self.__spot is None:
                self.get_window().set_cursor(None)
            return True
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
        elif spot == "mark":
            self.emit("mark", tile)
        elif spot in ("on", "back"):
            self.slide(tile, self.__width * (0.7 if spot == "on" else -0.7))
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
        wanted = self.__wanted
        # Only higher or lower: every cover keeps its place, and the wall
        # still goes where it was going
        stays = allocation.width == self.__width and wanted is not None
        keep = not stays and opened is not None and\
            opened.box is not None and (
                wanted is not None or self.__in_sight(opened))
        self.__width = allocation.width
        self.__wanted = None
        self.__place(False)
        if stays:
            self.__wanted = max(0, min(wanted, self.adjustment.get_upper() -
                                       self.adjustment.get_page_size()))
            self.__start_ticking()
        elif keep:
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
                if tile.kind != "list" and tile.key == key or\
                        key in tile.behind:
                    self.__queue_tile(tile)
        for tile in self.__heads:
            if tile.kind == "list" and any(row.key == key for row in
                                           tile.rows[:MOST_ROWS]):
                self.__queue_tile(tile)


def as_rgb(color):
    """
        "#4a5568" as numbers
        @param color as str
        @return (int, int, int)
    """
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def as_image(cover, side=72):
    """
        A cover as a small picture one can work with
        @param cover as Cover
        @param side as int
        @return Image
    """
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, side, side)
    cr = cairo.Context(surface)
    cr.scale(side / cover.size, side / cover.size)
    cr.set_source_surface(cover.surface, 0, 0)
    cr.paint()
    surface.flush()
    return Image.frombytes("RGB", (side, side), bytes(surface.get_data()),
                           "raw", "BGRX", surface.get_stride(), 1)


def as_surface(image, scale):
    """
        A picture to be drawn at the screen's own fineness
        @param image as Image
        @param scale as int
        @return cairo.Surface
    """
    (w, h) = image.size
    data = bytearray(image.tobytes("raw", "BGRX"))
    surface = cairo.ImageSurface.create_for_data(
        data, cairo.FORMAT_RGB24, w, h, w * 4)
    surface.set_device_scale(scale, scale)
    return surface


def make_list(rows):
    """
        A list of songs as one large tile
        @param rows as [Row]
        @return Tile
    """
    tile = Tile("list", count=len(rows))
    tile.rows = rows
    return tile
