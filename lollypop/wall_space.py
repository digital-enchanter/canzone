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
from gi.repository import (Gdk, GdkPixbuf, GLib, GObject, Gtk, Pango,
                           PangoCairo)

from collections import OrderedDict, deque
from math import (
    atan, cos, degrees, exp, log, pi, radians, sin, sqrt, tan)
from threading import Condition, Thread
from time import sleep

from lollypop.define import App
from lollypop.logger import Logger
from lollypop.wall_canvas import THIN
from lollypop.wall_gl import Gl, Headless, Scene, levels_of
from lollypop.wall_letters import Painter
from lollypop.wall_order import SAYS, WAYS, signs_of
from lollypop.wall_shapes import (
    LOOSE, NAMES, PICTURE, SIDE, SPHERE, WALL, Sphere, Stones, around,
    at_side, cells_for, columns_of, compose, looked_at, reach, seen_at, turned)
from lollypop.wall_accent import MAKER, accent
from lollypop.wall_theme import (
    GROW_MS, GROWN, REST, TEXT, TEXT2, IconButton, ease, icon, now, rgb,
    rounded, wheel)

"""
    The covers in other shapes than the wall: sideways, all around on the
    inside of a sphere, or as the stones of one big picture, the cover that
    plays. One movement from each to each: the covers fly.
"""

FLY_MS = 1050         # from one shape to another
SWAP_MS = 1400        # from one big picture to the next
OVER_MS = 800         # the same picture, laid for another window
ROWS_MS = 600         # more or fewer rows sideways
KEPT = 2200           # small pictures kept for the next page
STONE = 15            # px of a stone when the whole picture is seen
STILL = 200           # ms a size has to stand before a picture is laid for it
CLICK = 6             # px a press may move and still be a click
FOCAL = 1 / tan(radians(50) / 2)
GROWS = GROWN / REST - 1
(NEAR, FAR) = (26, 96)          # degrees seen in the sphere, up and down
HIGH = 104            # px of the slider in the tool
(LARGE, SMALL) = (320, 130)     # its ends: from one cover to the next, px
FEW = 9               # fewer covers than that hang flat, whatever the shape


class OnChip(Gtk.GLArea):
    """
        Where the graphics chip draws straight into the window
    """

    def __init__(self, begin, draw):
        """
            Init area
            @param begin as callable => (Gl): there is a chip
            @param draw as callable => (int, int): px
        """
        Gtk.GLArea.__init__(self)
        self.failed = None
        self.__begin = begin
        self.__draw = draw
        self.set_required_version(3, 3)
        self.set_auto_render(False)
        self.set_has_depth_buffer(False)
        self.set_has_alpha(True)
        self.connect("realize", self.__on_realize)
        self.connect("render", self.__on_render)

    def current(self):
        """
            What is asked of the chip now is meant for here
        """
        self.make_current()

    def again(self):
        """
            Draw soon
        """
        self.queue_render()

    def __on_realize(self, area):
        self.make_current()
        error = self.get_error()
        if error is not None:
            self.failed = error.message
            return
        try:
            self.__begin(Gl())
        except Exception as e:
            self.failed = str(e)

    def __on_render(self, area, context):
        if self.failed is None:
            scale = self.get_scale_factor()
            self.__draw(self.get_allocated_width() * scale,
                        self.get_allocated_height() * scale)
        return True


class ReadBack(Gtk.DrawingArea):
    """
        Where it can't: it draws beside, and the picture is copied over
    """

    def __init__(self, begin, draw):
        """
            Init area
            @param begin as callable
            @param draw as callable
        """
        Gtk.DrawingArea.__init__(self)
        self.failed = None
        self.__draw = draw
        try:
            self.__sheet = Headless()
            begin(self.__sheet.gl)
        except Exception as e:
            self.failed = str(e)
        self.connect("draw", self.__on_draw)

    def current(self):
        """
            What is asked of the chip now is meant for here
        """
        self.__sheet.make_current()

    def again(self):
        """
            Draw soon
        """
        self.queue_draw()

    def __on_draw(self, widget, cr):
        if self.failed is not None:
            return
        scale = self.get_scale_factor()
        (w, h) = (self.get_allocated_width() * scale,
                  self.get_allocated_height() * scale)
        self.__sheet.begin(w, h)
        self.__draw(w, h)
        surface = cairo.ImageSurface.create_for_data(
            self.__sheet.read(), cairo.FORMAT_ARGB32, w, h, w * 4)
        cr.scale(1 / scale, -1 / scale)
        cr.set_source_surface(surface, 0, -h)
        cr.paint()
        surface.finish()


class Loader:
    """
        Makes the chip's pictures beside the window's own work
    """

    def __init__(self, covers, done):
        """
            Init loader
            @param covers as Covers
            @param done as callable => something is ready
        """
        self.__covers = covers
        self.__done = done
        self.__bell = Condition()
        self.__small = deque()
        self.__fine = []
        # What is painted anew because its colour is another, or because a
        # picture came for it, before all else
        self.__anew = deque()
        # How often the colour of the names changed: a name painted before
        # the last time is never handed over
        self.__round = 0
        # Who has no picture: their names hang there, and nobody looks for
        # a picture again until one comes
        self.bare = set()
        self.__told = False
        self.__painter = Painter(covers)
        self.letters = "divider"
        self.thin = THIN
        self.ready = deque()
        for i in range(3):
            Thread(target=self.__work, name="space-%d" % i,
                   daemon=True).start()

    def want(self, small=None, fine=None):
        """
            Ask for pictures; whatever was asked before and isn't begun is
            forgotten
            @param small as [(int, int, str, Tile)]/None => page, cover
            @param fine as the same, the most wanted last
        """
        with self.__bell:
            if small is not None:
                self.__small = deque(small)
            if fine is not None:
                self.__fine = list(fine)
            self.__bell.notify_all()

    def paint_anew(self, wanted):
        """
            Paint again what hangs there without a picture: its colour is
            another. Names in the colour before that wait to be handed over
            are thrown away, and those being painted never arrive. Whatever
            else was asked for stays asked for
            @param wanted as [(int, bool, int, str, Tile)] => page, True for
                   a fine one, cover. Only those without a picture count
            @return the same => those that are painted
        """
        with self.__bell:
            self.__round += 1
            wanted = [w for w in wanted if w[3] in self.bare]
            self.__anew = deque([w for w in self.__anew
                                 if w[3] not in self.bare] + wanted)
            rest = [r for r in self.ready if not r[6]]
            self.ready.clear()
            self.ready.extend(rest)
            self.__bell.notify_all()
        return wanted

    def load_again(self, wanted):
        """
            A picture came for somebody whose name hangs there
            @param wanted as [(int, bool, int, str, Tile)] => see paint_anew
        """
        with self.__bell:
            self.__anew.extend(wanted)
            self.__bell.notify_all()

    def heard(self):
        """
            What was ready is being taken
        """
        self.__told = False

    def __work(self):
        while True:
            with self.__bell:
                while not self.__fine and not self.__small and\
                        not self.__anew:
                    self.__bell.wait()
                anew = bool(self.__anew)
                if anew:
                    (page, is_fine, i, key, tile) = self.__anew.popleft()
                else:
                    is_fine = bool(self.__fine)
                    (page, i, key, tile) = self.__fine.pop() if is_fine\
                        else self.__small.popleft()
                number = self.__round
            while True:
                levels = tiny = None
                is_name = False
                try:
                    side = 320 if is_fine else 64
                    if tile.kind == "mark":
                        pixbuf = self.__painter.pixbuf(
                            tile, 320 if is_fine else 160, self.letters,
                            self.thin)
                    else:
                        pixbuf = None if key in self.bare else\
                            self.__covers.load(
                                key, 320 if is_fine else self.__covers.size)
                        if pixbuf is None:
                            self.bare.add(key)
                            pixbuf = named(tile.name, tile.artists)
                            is_name = True
                    levels = pyramid(pixbuf, side)
                    if not is_fine:
                        tiny = points(pixbuf, 3)
                except Exception as e:
                    Logger.warning("Loader::__work(): %s: %s", key, e)
                with self.__bell:
                    late = is_name and number != self.__round
                    number = self.__round
                    if not late:
                        self.ready.append((page, is_fine, i, key, levels,
                                           tiny, is_name))
                # A name in a colour that is gone: whoever asked for all of
                # them anew has asked again, anything else is painted again
                if not late or anew:
                    break
            if late:
                continue
            if not self.__told:
                self.__told = True
                # Before the next drawing: a slow window would never get to it
                GLib.idle_add(self.__done, priority=GLib.PRIORITY_HIGH_IDLE)



class Space(Gtk.Overlay):
    """
        The covers of a page, in another shape than the wall
    """
    __gsignals__ = {
        "play": (GObject.SignalFlags.RUN_FIRST, None,
                 (GObject.TYPE_PYOBJECT, int)),
        "pause": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "artist": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "menu": (GObject.SignalFlags.RUN_FIRST, None,
                 (GObject.TYPE_PYOBJECT, GObject.TYPE_PYOBJECT)),
        # A letter or a month was pressed
        "mark": (GObject.SignalFlags.RUN_FIRST, None,
                 (GObject.TYPE_PYOBJECT,)),
        # Another shape, or another size
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, covers, canvas):
        """
            Init space
            @param covers as Covers
            @param canvas as WallCanvas => the wall itself
        """
        Gtk.Overlay.__init__(self)
        self.set_no_show_all(True)
        self.__covers = covers
        self.__canvas = canvas
        # The letters or months of a wall that has no tiles for them, each
        # with the cover it would stand before; and how many covers are
        # enough here
        self.signs = []
        self.enough = 4000
        self.__screen = None
        self.__scene = None
        self.__loader = None
        self.__smalls = OrderedDict()
        self.__tick_id = None
        self.__last_tick = 0
        # The page
        self.__page = 0
        (self.__wide, self.__high) = (1, 1)
        self.__active = False
        self.__none = set()
        self.__scene_top = []
        self.__fine_since = 0
        self.__track = (0, 0)
        self.__steps = 0
        self.__at_once = False
        self.__waits_since = 0
        self.__tiles = []
        self.__keys = []
        # Of these tiles: which of the wall's they are, how many of them hang
        # on the wall at all, and what the sphere's signs stand for
        self.__chosen = []
        self.__real = 0
        self.__signs = []
        self.__hangs = None
        self.__usable = False
        (self.__sphere, self.__sphere_for) = (Sphere(0), 0)
        self.__stones = None
        self.__shown = []
        self.__tiny = {}
        self.__coming = {}
        self.__sharpening = {}
        self.__fine = []
        self.__slots = OrderedDict()
        self.__asked = set()
        self.__dirty = None
        self.__playing = None
        self.__is_playing = False
        self.__look_at = 0
        # The shape, and the way from the one before
        self.__few = False
        self.__from = self.__to = WALL
        self.__since = 0
        self.__waits = None
        # Sideways
        self.__rows = self.__rows_to = 0
        self.__rows_since = 0
        self.__side = self.__side_from = 0
        self.__side_speed = 0
        self.__side_to = None
        # The sphere
        (self.__yaw, self.__pitch) = (0, 0)
        self.__turn_speed = (0, 0)
        self.__turn_to = None
        self.__view = self.__view_to = self.__wished = 52
        # How far up and down there are covers in the sphere
        self.__reach = pi / 2
        self.__lean = [0, 0]
        # The big picture
        self.__picture = {}
        self.__grid = (0, 0, 0)
        # What was asked for last, and what the picture that lies there
        # shows: the page, the cover, the stones across and down
        self.__picture_of = self.__picture_is = None
        self.__composing = 0
        # One is laid at a time, and none while the window's size keeps
        # changing: what waits for its turn, and for the size to rest
        self.__laying = False
        self.__order = None
        self.__still_id = None
        self.__swap = 0
        self.__swap_ms = SWAP_MS
        # The stones of a picture alone, while they still lie over those of
        # the one before
        self.__alone = None
        # It was laid before every cover's colours were known
        self.__gaps = False
        self.__zoom = self.__zoom_to = 1
        self.__anchor = None
        self.__pan = [0, 0]
        self.__pan_speed = (0, 0)
        # The mouse
        self.__pointer = None
        self.__hover = None
        self.__grows = {}
        # Somebody moved around in here: the wall follows when it comes back
        self.__strayed = False
        self.__press = None
        self.__trail = []
        self.__touched = 0
        self.__words = Gtk.DrawingArea()
        # It lies above the covers. With a window of its own it would take
        # all the mouse does, whatever its overlay says about letting it
        # through
        self.__words.set_has_window(False)
        self.__words.connect("draw", self.__on_draw_words)
        self.connect("size-allocate", self.__on_size)
        self.connect("map", self.__on_map)
        canvas.connect("hung", lambda x: self.__on_hung())
        covers.connect("loaded", self.__on_cover)
        accent.connect("changed", self.__on_accent)
        # Covers whose names are painted in another colour, and not here yet
        self.__anew = set()

#######################
# THE SHAPE           #
#######################
    @property
    def shape(self):
        """
            The shape shown, or on its way
            @return str
        """
        return NAMES[self.__waits if self.__waits is not None else self.__to]

    @property
    def is_usable(self):
        """
            True if the page is a wall of covers, and nothing else
            @return bool
        """
        return self.__usable

    @property
    def is_shown(self):
        """
            True if the covers hang here and not on the wall
            @return bool
        """
        return self.get_visible()

    @property
    def is_still(self):
        """
            True if nothing flies or waits, for tests
            @return bool
        """
        return self.__waits is None and self.__from == self.__to and\
            not self.__swap and not self.__rows_since

    def set_shape(self, name, at_once=False):
        """
            Let the covers fly into another shape
            @param name as str => in NAMES
            @param at_once as bool => without the flight
            @return bool => False if this desktop can't
        """
        shape = NAMES.index(name)
        if shape == (self.__waits if self.__waits is not None
                     else self.__to):
            return True
        if shape != WALL and not self.__make_screen():
            return False
        if shape != WALL and (not self.__usable or self.__few):
            # A page that is no wall of covers, or has too few of them: with
            # the next one
            (self.__from, self.__to) = (shape, shape)
            self.emit("changed")
            return True
        if shape == WALL:
            self.__take_size(WALL)
        if not self.__active:
            self.__canvas.close_opened()
            self.__hang()
        if self.__to != shape:
            self.__take_size(shape)
        self.__waits = shape
        self.__touched = now()
        # Whoever switched movements off for the desktop gets none here
        at_once = at_once or not Gtk.Settings.get_default().get_property(
            "gtk-enable-animations")
        self.__waits_since = now() - (10000 if at_once else 0)
        self.__at_once = at_once
        if not self.__tiles:
            # Nothing hangs here: nothing can fly
            (self.__waits, self.__from, self.__to) = (None, shape, shape)
            self.emit("changed")
            return True
        if shape == PICTURE:
            self.__compose()
        elif shape == SPHERE and self.__to != SPHERE:
            (self.__yaw, self.__pitch) = self.__place_of_playing()
            self.__turn_speed = (0, 0)
            self.__turn_to = None
        elif shape == SIDE and self.__to != SIDE:
            self.__side_speed = 0
            self.__side = self.__side_for(self.__playing or 0)
        elif shape == WALL:
            self.__canvas.close_opened()
            if self.__strayed and self.__stones is not None:
                # The wall comes along to where somebody looked
                self.__canvas.stand_at(self.__tiles[self.__middle])
            if self.__stones is not None and self.__screen is not None:
                # It may hang otherwise than when they left it
                self.__put_on_wall(self.__stones)
                self.__screen.current()
                self.__scene.set_stones(self.__stones.fixed,
                                        self.__stones.loose)
        self.__strayed = False
        if shape in (SIDE, SPHERE):
            self.__want_small(shape)
        self.__start()
        self.emit("changed")
        return True

    @property
    def size(self):
        """
            How many covers are seen: 0 few and large, 1 many and small
            @return float
        """
        if self.__to == SIDE:
            return (self.__rows_to - 2) / max(1, self.__most_rows - 2)
        elif self.__to == SPHERE:
            return (self.__view_to - NEAR) / (self.__far - NEAR)
        elif self.__to == PICTURE:
            return 1 - log(self.__zoom_to) / log(self.__most_zoom)
        return 0

    def set_size(self, value):
        """
            Show more covers, or fewer and larger
            @param value as float => see size
        """
        value = max(0, min(1, value))
        self.__touched = now()
        if self.__to == SIDE:
            self.__set_rows(round(2 + value * (self.__most_rows - 2)))
        elif self.__to == SPHERE:
            self.__see(NEAR + value * (self.__far - NEAR))
        elif self.__to == PICTURE:
            self.__zoom_to = self.__most_zoom ** (1 - value)
            self.__anchor = None
        self.__start()

    @property
    def pitch(self):
        """
            How large the covers are here, measured as on the wall: from one
            to the next. In the big picture that says nothing: it is one
            only as long as all of it is seen
            @return float/None
        """
        if self.__to == SIDE:
            return self.__high / max(1, self.__rows_to)
        elif self.__to == SPHERE and self.__sphere is not None:
            return tan(self.__sphere.step / 2) * self.__high /\
                tan(radians(self.__view_to) / 2)
        return None

    def set_pitch(self, pitch):
        """
            Show the covers as large as that, or as nearly as it goes here
            @param pitch as float => see pitch
        """
        self.__touched = now()
        if self.__to == SIDE:
            self.__set_rows(self.__rows_for(pitch))
        elif self.__to == SPHERE:
            self.__see(self.__view_for(pitch))
        self.__start()

    @property
    def is_one_size(self):
        """
            True if the covers are as large in every shape
            @return bool
        """
        return App().settings.get_value("one-size").get_boolean()

    def __rows_for(self, pitch):
        return round(self.__high / max(1, pitch))

    def __view_for(self, pitch):
        return degrees(2 * atan(tan(self.__sphere.step / 2) * self.__high /
                                max(1, pitch)))

    def __keep_size(self):
        """
            Somebody came nearer here, or went back: so large the covers are
            everywhere now
        """
        pitch = self.pitch
        if pitch is not None and self.is_one_size:
            App().settings.set_value("cover-pitch", GLib.Variant(
                "i", round(max(110, min(420, pitch)))))

    def __take_size(self, shape):
        """
            Hang the covers as large as they are elsewhere, before they come
            @param shape as int
        """
        if not self.is_one_size or self.__sphere is None:
            return
        pitch = App().settings.get_value("cover-pitch").get_int32()
        if shape == SIDE:
            self.__rows = self.__rows_to = max(2, min(
                self.__most_rows, self.__rows_for(pitch)))
        elif shape == SPHERE:
            self.__wished = max(self.__near, min(FAR, self.__view_for(pitch)))
            self.__view = self.__view_to = min(self.__wished, self.__far)
        elif shape == WALL:
            self.__canvas.set_pitch(pitch)

    def set_playing(self, album_id, track_id, is_playing):
        """
            Say what plays
            @param album_id as int
            @param track_id as int
            @param is_playing as bool
        """
        self.__is_playing = is_playing
        found = None
        if track_id:
            for (i, tile) in enumerate(self.__tiles):
                if tile.album_id == album_id and tile.is_music and (
                        track_id in tile.only if tile.only is not None else
                        tile.kind == "album" or tile.track_id == track_id):
                    found = i
                    break
        self.__track = (album_id, track_id)
        if found == self.__playing:
            return
        (was, self.__playing) = (self.__playing, found)
        if self.__stones is None:
            return
        for i in (was, found):
            if i is not None and i < len(self.__shown):
                self.__dress(i)
        if not self.__active:
            return
        if PICTURE in (self.__to, self.__waits):
            # A window that is closed while the music goes on shows no
            # picture: it is laid when it comes back
            if self.get_toplevel().get_mapped():
                self.__compose()
        elif found is not None and now() - self.__touched > 4000:
            # Nobody is looking around: turn to what plays now
            if self.__to == SPHERE:
                self.__turn_to = self.__place_of_playing()
            elif self.__to == SIDE:
                self.__side_to = self.__side_for(found)
        self.__start()

    def go_to(self, name):
        """
            Turn to a letter or a month
            @param name as str => what its tile says
        """
        if not self.__active:
            return
        for (at, start, until) in self.__signs:
            if self.__tiles[at].name == name:
                self.__touched = now()
                self.__strayed = True
                self.__side_speed = 0
                self.__turn_speed = (0, 0)
                if self.__to == SPHERE:
                    self.__turn_to = self.__place_of(at)
                elif self.__to == SIDE:
                    self.__side_to = self.__side_for(
                        at if at < self.__real else start)
                self.__start()

    def move_by(self, x, y):
        """
            Look further, by the keys
            @param x as float => parts of the window
            @param y as float
        """
        self.__touched = now()
        self.__strayed = True
        (w, h) = (self.__wide, self.__high)
        if self.__to == SIDE:
            at = self.__side if self.__side_to is None else self.__side_to
            self.__side_to = self.__in_side(at + (x + y) * w)
        elif self.__to == SPHERE:
            (yaw, pitch) = self.__turn_to or (self.__yaw, self.__pitch)
            self.__turn_to = (yaw + x * 1.2, self.__tilt(pitch - y * 0.9))
        elif self.__to == PICTURE:
            self.__pan[0] += x * w / 3
            self.__pan[1] += y * h / 3
        self.__start()

    def turn_wheel(self, event, x=None, y=None):
        """
            The wheel, or two fingers on the touchpad: sideways it moves the
            covers. In the sphere and the big picture the wheel comes nearer
            or goes back, as on a map; fingers turn the sphere
            @param event as Gdk.EventScroll
            @param x as float/None => where the mouse is, None if elsewhere
            @param y as float/None
        """
        (dx, dy, fingers) = wheel(event)
        if not dx and not dy:
            return
        control = event.state & Gdk.ModifierType.CONTROL_MASK
        self.__touched = now()
        self.__strayed = True
        if self.__to == SIDE and control:
            self.__steps += dy / (6 if fingers else 1)
            if abs(self.__steps) >= 0.95:
                self.__set_rows(self.__rows_to +
                                (1 if self.__steps > 0 else -1))
                self.__steps = 0
                self.__keep_size()
                self.emit("changed")
        elif self.__to == SIDE:
            at = self.__side if self.__side_to is None else self.__side_to
            self.__side_speed = 0
            # Nobody's fingers move quite straight
            self.__side_to = self.__in_side(
                at + (dx if abs(dx) > abs(dy) else dy) *
                self.__high / self.__rows_to * (0.75 if fingers else 1.5))
        elif self.__to == SPHERE and fingers and not control:
            self.__turn_to = None
            self.__turn_speed = (0, 0)
            much = 160 / self.__high / self.__focal()
            self.__turn(dx * much / max(0.35, cos(self.__pitch)), -dy * much)
        elif self.__to == SPHERE:
            self.__see(self.__view_to + dy * (1.2 if fingers else 5))
            self.__turn(dx * 0.1, 0)
            self.__keep_size()
            self.emit("changed")
        elif self.__to == PICTURE:
            self.__zoom_at(x, y, (1.06 if fingers else 1.28) ** -dy)
        self.__start()

    def where(self, i):
        """
            Where a cover shows now, for tests and for its name
            @param i as int => which cover
            @return (float, float, float)/None => middle, half its side
        """
        stone = self.__stones.of[i][0]
        if self.__to == PICTURE:
            stone = next((s for s in self.__stones.of[i]
                          if s in self.__stones.in_cell.values()), None)
        return None if stone is None else self.__spot(stone)

    @property
    def view(self):
        """
            Where one looks, for tests
            @return dict
        """
        return {"side": self.__side, "yaw": self.__yaw, "rows":
                self.__rows_to, "pitch": self.__pitch, "view": self.__view,
                "zoom": self.__zoom, "pan": tuple(self.__pan),
                "playing": self.__playing, "loaded": sum(
                    1 for v in self.__shown if v >= 1),
                "fine": len(self.__slots), "stones": len(self.__stones or ()),
                "picture": len(self.__picture), "hover": self.__hover,
                "grid": self.__grid}

#######################
# PRIVATE: THE PAGE   #
#######################
    def __make_screen(self):
        """
            Find out how this desktop can draw it, once
            @return bool
        """
        if self.__screen is not None:
            return self.__screen.failed is None
        self.__loader = Loader(self.__covers, self.__on_ready)
        display = type(Gdk.Display.get_default()).__name__
        kinds = [ReadBack] if "Broadway" in display else [OnChip, ReadBack]
        for kind in kinds:
            screen = kind(self.__begin, self.__draw)
            self.add(screen)
            screen.show()
            screen.realize()
            self.__screen = screen
            if screen.failed is None:
                break
            Logger.warning("Space: %s can't: %s", kind.__name__,
                           screen.failed)
            self.remove(screen)
        if self.__screen.failed is not None:
            return False
        self.add_overlay(self.__words)
        self.set_overlay_pass_through(self.__words, True)
        self.__words.show()
        screen = self.__screen
        screen.add_events(Gdk.EventMask.POINTER_MOTION_MASK |
                          Gdk.EventMask.LEAVE_NOTIFY_MASK |
                          Gdk.EventMask.BUTTON_PRESS_MASK |
                          Gdk.EventMask.BUTTON_RELEASE_MASK |
                          Gdk.EventMask.SCROLL_MASK |
                          Gdk.EventMask.SMOOTH_SCROLL_MASK |
                          Gdk.EventMask.TOUCH_MASK)
        screen.connect("motion-notify-event", self.__on_motion)
        screen.connect("leave-notify-event", self.__on_leave)
        screen.connect("button-press-event", self.__on_press)
        screen.connect("button-release-event", self.__on_release)
        screen.connect("scroll-event", self.__on_scroll)
        self.__pinch = Gtk.GestureZoom.new(screen)
        self.__pinch.connect("begin", self.__on_pinch_begin)
        self.__pinch.connect("scale-changed", self.__on_pinch)
        return True

    def __begin(self, gl):
        """
            There is a chip: a scene for it. It knows no pictures yet
            @param gl as Gl
        """
        self.__scene = Scene(gl)
        self.__page += 1

    def __on_hung(self):
        """
            The wall got other covers
        """
        covers = sum(1 for t in self.__canvas.tiles if t.kind != "mark")
        self.__usable = not self.__canvas.heads and covers > 0
        # So few make no sphere: they hang flat, and the shape waits for the
        # next page
        self.__few = covers < FEW
        shape = self.__waits if self.__waits is not None else self.__to
        if shape == WALL or not self.__usable or self.__few:
            if self.__active:
                self.__waits = None
                self.__from = self.__to = shape
                self.__leave(False)
            self.emit("changed")
            return
        (was, real) = (self.__keys, self.__real)
        if self.__active and self.__choose() == (was, real):
            # The same covers, read again: they stay where they hang
            self.__playing = None
            self.set_playing(*self.__track, self.__is_playing)
            self.emit("changed")
            return
        self.__hang(was)
        self.__waits = None
        self.__from = self.__to = shape
        self.__appear()
        self.emit("changed")
        if self.__to == PICTURE:
            self.__compose()
        self.__feel()
        self.__start()

    def __choose(self):
        """
            Which of the wall's covers come here, and the signs among them
            @return ([str], int) => who they are, how many hang on the wall
        """
        tiles = self.__canvas.tiles
        self.__loader.letters = self.__canvas.letters
        self.__loader.thin = 1 if self.__canvas.square else THIN
        (self.__chosen, self.__signs) = signs_of(
            tiles, [at for (mark, at) in self.signs],
            min(self.enough, self.__scene.most))
        self.__real = len(self.__chosen)
        self.__tiles = [tiles[i] for i in self.__chosen]
        if self.__signs and self.__signs[0][0] >= self.__real:
            self.__tiles += [mark for (mark, at) in
                             self.signs[:len(self.__signs)]]
        self.__keys = [self.__key(t) for t in self.__tiles]
        return (self.__keys, self.__real)

    def __key(self, tile):
        """
            Whose picture it is; a letter's changes with what stands behind it
            @param tile as Tile
            @return str
        """
        return tile.key if tile.kind != "mark" else "%s %d %s %s %s" % (
            tile.key, tile.count, self.__canvas.letters,
            self.__canvas.square, tile.behind[:1])

    def __put_on_wall(self, stones):
        """
            Tell the stones where on the wall their covers hang
            @param stones as Stones
        """
        numbers = self.__canvas.numbers
        numbers = [numbers[i] for i in self.__chosen if i < len(numbers)]
        if len(numbers) < self.__real:
            return
        unseen = set(range(self.__real, len(self.__tiles)))
        if self.__canvas.square and self.__canvas.is_shelved:
            # Thin on the shelf, square here: they grow out of their places
            unseen |= {i for (i, t) in enumerate(self.__tiles)
                       if t.kind == "mark"}
        numbers += [numbers[start] for (at, start, until) in self.__signs
                    if at >= self.__real]
        stones.hang(numbers, unseen)

    def __make_stones(self, sphere, before, after, under=()):
        """
            The stones for the covers chosen
            @param sphere as Sphere
            @param before as dict => see Stones
            @param after as dict
            @param under as list
            @return Stones
        """
        return Stones(len(self.__tiles), sphere, before, after, self.__hangs,
                      [start for (at, start, until) in self.__signs
                       if at >= self.__real],
                      {i for (i, t) in enumerate(self.__tiles)
                       if t.kind == "mark" and not self.__canvas.square},
                      THIN, under)

    def __hang(self, was=[]):
        """
            Take the wall's covers over
            @param was as [str] => who hung here before
        """
        if not self.__make_screen():
            return
        self.__page += 1
        self.__active = True
        box = self.__canvas.get_allocation()
        if box.width > 50:
            (self.__wide, self.__high) = (box.width, box.height)
        (keys, real) = self.__choose()
        count = len(self.__tiles)
        # New songs came in: one keeps looking where one looked
        stays = keys[-30:] == was[-30:]
        self.__rows = self.__rows_to = min(self.__most_rows, max(2, (
            self.__rows_to or round(self.__high / 200))))
        self.__rows_since = 0
        if self.__sphere_for != count:
            (self.__sphere, self.__sphere_for) = (Sphere(count), count)
        self.__hangs = around(self.__signs, self.__sphere) if\
            self.__signs else None
        self.__reach = reach(self.__hangs, self.__sphere)
        self.__view = self.__view_to = min(self.__wished, self.__far)
        self.__take_size(SPHERE)
        self.__take_size(SIDE)
        self.__pitch = self.__tilt(self.__pitch)
        self.__shown = [0.0] * count
        self.__fine = [0.0] * count
        self.__tiny = {}
        self.__picture = {}
        self.__picture_of = self.__picture_is = None
        self.__alone = None
        self.__gaps = False
        self.__coming.clear()
        self.__sharpening.clear()
        self.__slots.clear()
        self.__asked.clear()
        self.__none.clear()
        self.__anew.clear()
        self.__grows.clear()
        self.__hover = None
        self.__playing = None
        self.__side = self.__in_side(self.__side if stays else 0)
        self.__side_to = None
        self.__screen.current()
        self.__scene.set_layers(count)
        self.__lay_stones(self.__make_stones(self.__sphere, {}, {}))
        for i in range(count):
            kept = self.__smalls.get(keys[i])
            if kept is not None:
                self.__smalls.move_to_end(keys[i])
                self.__scene.put_small(i, kept[0])
                self.__tiny[i] = kept[1]
                self.__shown[i] = 1.0
                self.__dress(i)
        self.__loader.want(fine=[])
        self.__want_small()
        self.set_playing(*self.__track, self.__is_playing)

    def __appear(self):
        """
            From here on it is seen, and the wall isn't
        """
        if not self.get_visible():
            self.show()
            self.__canvas.set_child_visible(False)

    def __leave(self, landed):
        """
            The wall takes over again
            @param landed as bool => the covers flew there
        """
        self.__active = False
        self.hide()
        self.__canvas.set_child_visible(True)
        self.__loader.want(small=[], fine=[])
        self.__pointer = self.__hover = None
        if landed:
            (self.__tiles, self.__signs) = ([], [])
            self.__canvas.open_playing()
            self.__canvas.grab_focus()

    def __lay_stones(self, stones):
        """
            Other stones, as they look now
            @param stones as Stones
        """
        self.__stones = stones
        self.__put_on_wall(stones)
        self.__grows.clear()
        self.__hover = None
        for i in range(len(self.__tiles)):
            self.__dress(i)
        self.__dirty = None
        self.__screen.current()
        self.__scene.set_stones(self.__stones.fixed, self.__stones.loose)

    def __dress(self, i):
        """
            A cover's stones show how it looks now
            @param i as int
        """
        slot = self.__slots.get(i, -1)
        fine = ease(self.__fine[i]) if slot >= 0 else 0
        loose = self.__stones.loose
        plays = 1 if i == self.__playing else 0
        for (j, stone) in enumerate(self.__stones.of[i]):
            at = stone * LOOSE
            loose[at + 1] = slot
            loose[at + 2] = fine
            loose[at + 5] = plays
            loose[at + 6] = ease(self.__shown[i])
        self.__soil(min(self.__stones.of[i]), max(self.__stones.of[i]))

    def __soil(self, first, last):
        """
            The chip has to hear of these stones
            @param first as int
            @param last as int
        """
        if self.__dirty is None:
            self.__dirty = [first, last]
        else:
            self.__dirty[0] = min(self.__dirty[0], first)
            self.__dirty[1] = max(self.__dirty[1], last)

#######################
# PRIVATE: PICTURES   #
#######################
    def __on_ready(self):
        """
            Pictures are waiting to be taken
            @return bool
        """
        self.__loader.heard()
        if self.__active:
            self.__start()
        else:
            self.__loader.ready.clear()
        return False

    def __take_pictures(self, time):
        """
            Hand over what was made, a few at a time
            @param time as float
        """
        ready = self.__loader.ready
        (small, fine) = (60, 5)
        self.__screen.current()
        while ready and small and fine:
            (page, is_fine, i, key, levels, tiny, is_name) = ready.popleft()
            if page != self.__page:
                continue
            if is_fine:
                self.__asked.discard(i)
                if levels is None:
                    self.__none.add(i)
                    continue
                if i in self.__slots:
                    slot = self.__slots[i]
                elif len(self.__slots) < self.__scene.slots:
                    slot = len(self.__slots)
                else:
                    (gone, slot) = self.__slots.popitem(last=False)
                    self.__fine[gone] = 0.0
                    self.__sharpening.pop(gone, None)
                    self.__dress(gone)
                self.__slots[i] = slot
                self.__scene.put_fine(slot, levels)
                if self.__fine[i] < 1:
                    self.__sharpening[i] = time
                fine -= 1
            else:
                if levels is None:
                    # No picture anywhere: a dark stone
                    self.__none.add(i)
                    (levels, tiny) = (dark(self.__scene.small),
                                      bytes([32, 35, 41] * 9))
                else:
                    self.__smalls[key] = (levels, tiny)
                    while len(self.__smalls) > KEPT:
                        self.__smalls.popitem(last=False)
                self.__scene.put_small(i, levels)
                self.__tiny[i] = tiny
                if self.__gaps and len(self.__tiny) >= len(self.__tiles):
                    # The big picture was laid before all covers were
                    # known, with dark grey for the others, wherever they
                    # fell: once more, now that the last one is here
                    self.__gaps = False
                    self.__picture_of = self.__picture_is = None
                    if PICTURE in (self.__to, self.__waits):
                        self.__compose()
                # One that hangs there and only changed its colour stays
                if self.__shown[i] < 1:
                    self.__coming[i] = time
                if i in self.__anew:
                    self.__anew.discard(i)
                    if not self.__anew and self.__picture:
                        # The big picture is laid with the colours of now
                        self.__picture_of = self.__picture_is = None
                        self.__compose()
                small -= 1

    def __on_cover(self, covers, key):
        """
            A picture came for somebody who had none
            @param covers as Covers
            @param key as str
        """
        if self.__loader is None or key not in self.__loader.bare or\
                covers.is_missing(key):
            return
        self.__loader.bare.discard(key)
        self.__smalls.pop(key, None)
        if self.__active:
            # Its name hangs there: the picture takes its place
            self.__loader.load_again(
                [(self.__page, fine, i, key, self.__tiles[i])
                 for fine in (False, True)
                 for (i, k) in enumerate(self.__keys)
                 if k == key and (not fine or i in self.__slots)])

    def __on_accent(self, *ignore):
        """
            Another colour, or grey again: the names that hang where a cover
            is missing are painted anew, and nothing else is touched
        """
        if self.__loader is None:
            return
        # As it is now: the loader's threads go on adding to it
        for key in set(self.__loader.bare):
            self.__smalls.pop(key, None)
        if not self.__active:
            return
        # A fine one that was asked for may be among the names thrown away
        painted = self.__loader.paint_anew(
            [(self.__page, fine, i, key, self.__tiles[i])
             for fine in (False, True)
             for (i, key) in enumerate(self.__keys)
             if self.__tiles[i].kind != "mark" and
             (not fine or i in self.__slots or i in self.__asked)])
        self.__anew = {i for (page, fine, i, key, tile) in painted
                       if not fine and self.__shown[i]}

    def __want_small(self, shape=None):
        """
            Ask for the pictures that aren't here yet, those first that will
            be seen first
            @param shape as int => the one it will be
        """
        shape = self.__to if shape is None else shape
        wanted = [i for i in range(len(self.__tiles))
                  if not self.__shown[i] and i not in self.__coming]
        if shape == SPHERE:
            (yaw, pitch) = self.__turn_to or (self.__yaw, self.__pitch)
            look = (cos(pitch) * sin(yaw), sin(pitch), cos(pitch) * cos(yaw))

            def away(i):
                stone = self.__stones.of[i][0] * 16
                (lon, lat) = self.__stones.fixed[stone + 2:stone + 4]
                return -(look[0] * cos(lat) * sin(lon) + look[1] * sin(lat) +
                         look[2] * cos(lat) * cos(lon))
            wanted.sort(key=away)
        elif shape == SIDE:
            middle = (self.__side + self.__wide / 2) / self.__high *\
                self.__rows_to * self.__rows_to
            wanted.sort(key=lambda i: abs(i - middle))
        self.__loader.want(small=[(self.__page, i, self.__keys[i],
                                   self.__tiles[i]) for i in wanted])

    def __want_fine(self):
        """
            Ask for finer pictures of what is seen well
        """
        seen = self.__seen(self.__waits if self.__waits is not None and
                           self.__waits != PICTURE else self.__to)
        most = self.__scene.slots - 4
        wanted = []
        for i in seen[:most]:
            if i in self.__slots:
                self.__slots.move_to_end(i)
            elif i not in self.__none:
                wanted.append(i)
        if set(wanted) != self.__asked:
            self.__asked = set(wanted)
            self.__loader.want(fine=[(self.__page, i, self.__keys[i],
                                      self.__tiles[i])
                                     for i in reversed(wanted)])

    def __seen(self, shape):
        """
            Which covers are seen large enough for a finer picture, the
            nearest first
            @param shape as int
            @return [int]
        """
        (w, h) = (self.__wide, self.__high)
        scale = self.get_scale_factor()
        count = self.__real
        if shape == WALL:
            places = {i: n for (n, i) in enumerate(self.__chosen)}
            return [places[i] for i in self.__canvas.in_sight
                    if i in places]
        elif shape == SIDE:
            pitch = h / self.__rows_to
            if pitch * REST * scale < 74:
                return []
            at = self.__side if self.__side_to is None else self.__side_to
            first = int(max(0, at) / pitch)
            return list(range(first * self.__rows_to, min(count, (
                first + int(w / pitch) + 2) * self.__rows_to)))
        elif shape == SPHERE:
            focal = 1 / tan(radians(self.__view_to) / 2)
            if tan(self.__sphere.step / 2) * REST * focal * h * scale < 74:
                return []
            (yaw, pitch) = self.__turn_to or (self.__yaw, self.__pitch)
            look = turned(yaw, pitch)
            (a, b, c) = (-look[2], -look[5], -look[8])
            least = cos(min(1.5, radians(self.__view_to) * 0.62 * max(
                1, w / h)))
            found = []
            for (rank, stone) in self.__stones.at_place.items():
                (lon, lat) = self.__sphere.places[rank]
                level = cos(lat)
                near = a * level * sin(lon) + b * sin(lat) -\
                    c * level * cos(lon)
                if near > least:
                    found.append((-near, int(
                        self.__stones.loose[stone * LOOSE])))
            found.sort()
            return list(dict.fromkeys(i for (near, i) in found))
        cell = self.__cell
        if cell * scale < 60 or not self.__picture:
            return []
        found = []
        (cx, cy) = ((self.__pan[0] + w / 2) / cell,
                    (self.__pan[1] + h / 2) / cell)
        for x in range(int(self.__pan[0] / cell),
                       int((self.__pan[0] + w) / cell) + 1):
            for y in range(int(self.__pan[1] / cell),
                           int((self.__pan[1] + h) / cell) + 1):
                stone = self.__picture.get((x, y))
                if stone is not None:
                    found.append(((x - cx) ** 2 + (y - cy) ** 2, stone[0]))
        found.sort()
        return list(dict.fromkeys(i for (far, i) in found))

#######################
# PRIVATE: THE BIG    #
# PICTURE             #
#######################
    @property
    def __cell(self):
        return self.__grid[2] * self.__zoom

    @property
    def __most_zoom(self):
        return max(2, 260 / max(1, self.__grid[2] or STONE))

    def __compose(self):
        """
            Lay the cover that plays with all covers, beside the window's
            own work. That takes up to two seconds and, while it lasts, a
            number for every stone and every cover: so only one is laid at a
            time, and of those that were wanted meanwhile only the newest
        """
        (w, h) = (self.__wide, self.__high)
        # Letters are no stones of a picture
        covers = [i for i in range(self.__real)
                  if self.__tiles[i].kind != "mark"]
        # What plays may have no picture of its own: the next cover that has
        # one lends it
        at = covers[0] if self.__playing is None else self.__playing
        keys = [self.__tiles[i].key for i in [at] + [
            i for i in covers if i > at][:30] + covers[:30]]
        # A window a little larger has the same stones, only larger ones
        wanted = (self.__page, keys[0], *self.__stones_for(w, h)[:2])
        if wanted == self.__picture_of and (
                self.__picture or self.__laying or self.__order):
            return
        self.__picture_of = wanted
        self.__composing += 1
        if wanted == self.__picture_is and self.__picture:
            # What lies there is wanted again, as when an edge is pulled
            # out and back: what was begun meanwhile is given up
            self.__order = None
            return
        self.__order = (self.__composing, wanted, keys, covers, w, h)
        self.__lay_next()

    def __stones_for(self, w, h):
        """
            The stones a window is laid out with
            @param w as int
            @param h as int
            @return (int, int, float) => across, down, px of one
        """
        return cells_for(w, h, max(24, round(h / STONE)))

    def __lay_next(self):
        """
            Begin with what waits, if nothing is being laid
        """
        if self.__laying or self.__order is None:
            return
        (order, self.__order) = (self.__order, None)
        self.__laying = True
        Thread(target=self.__lay, daemon=True, args=(
            *order, self.__sphere, self.__picture, self.__grid,
            self.__to == PICTURE)).start()

    def __lay(self, number, wanted, keys, own, w, h, sphere, was, grid,
              shown):
        """
            See __compose()
            @param number as int => only the newest counts
            @param wanted as (int, str, int, int) => the page, the cover and
                   the stones, across and down
            @param keys as [str] => what the picture shows: the first of them
                   that has a cover
            @param own as [int] => the covers it can be laid with
            @param w as int
            @param h as int
            @param sphere as Sphere
            @param was as dict => the picture before
            @param grid as (int, int, float) => and its stones
            @param shown as bool => and if it is being looked at
        """
        def given_up():
            return number != self.__composing or wanted[0] != self.__page
        laid = None
        try:
            from PIL import Image
            from lollypop.wall_pictures import blurred, from_pixbuf
            # Every cover has to be known, but nobody waits for ever
            for i in range(60):
                if given_up() or len(self.__tiny) >= len(self.__tiles):
                    break
                sleep(0.05)
            (across, down, cell) = self.__stones_for(w, h)
            cover = None
            for key in keys:
                if given_up():
                    break
                cover = self.__covers.load(key, 720)
                if cover is not None:
                    break
            if cover is not None:
                picture = from_pixbuf(cover)
                side = round(down * 0.84)
                ground = blurred(picture, across * 3, down * 3)
                if ground.size != (across * 3, down * 3):
                    ground = ground.resize((across * 3, down * 3))
                ground = ground.convert("RGB")
                ground.paste(picture.convert("RGB").resize(
                    (side * 3, side * 3), Image.LANCZOS),
                    ((across - side) // 2 * 3, (down - side) // 2 * 3))
                grey = bytes([32, 35, 41] * 9)
                covers = b"".join(self.__tiny.get(i, grey) for i in own)
                whole = all(i in self.__tiny for i in own)
            # The heavy part comes now: not for a picture nobody wants
            if cover is not None and not given_up():
                (chosen, colors) = compose(ground.tobytes(), covers, across,
                                           down)
                after = {(n % across, n // across): (own[cover], colors[n])
                         for (n, cover) in enumerate(chosen)}
                stones = self.__make_stones(sphere, after, after)
                if not shown or not was:
                    laid = (after, (across, down, cell), stones, None, whole)
                elif grid[:2] == (across, down):
                    # Another song: the stones fly from the one to the other
                    laid = (after, (across, down, cell), self.__make_stones(
                        sphere, was, after), stones, whole)
                else:
                    # The same song in another window, as after its edge was
                    # pulled. Other stones in other places: nothing could
                    # fly without tearing the picture apart. So the old one
                    # stays under the new one, as it lies there, stretched,
                    # until that has grown over it
                    more = max(w / grid[0], h / grid[1]) / cell
                    under = [(i, (x + .5 - grid[0] / 2) * more +
                              across / 2 - .5, (y + .5 - grid[1] / 2) * more +
                              down / 2 - .5, color, more)
                             for ((x, y), (i, color)) in was.items()]
                    laid = (after, (across, down, cell), self.__make_stones(
                        sphere, {}, after, under), stones, whole)
        except Exception as e:
            Logger.error("Space::__lay(): %s", e)
        # Whatever came of it, the next one may begin
        GLib.idle_add(self.__on_laid, number, wanted, laid,
                      priority=GLib.PRIORITY_HIGH_IDLE)

    def __on_laid(self, number, wanted, laid):
        """
            The picture is ready, or it is none
            @param number as int
            @param wanted as (int, str, int, int) => see __lay()
            @param laid as (dict, (int, int, float), Stones, Stones/None,
                   bool)/None => the picture, its stones across, down and
                   their px, the stones, if they come out of the picture
                   before: the stones once they have come, and whether
                   every cover's colours were known
        """
        self.__laying = False
        if number != self.__composing or wanted[0] != self.__page:
            # Another one is wanted by now
            self.__lay_next()
            return False
        if laid is None:
            if self.__waits == PICTURE:
                self.__waits = None
                self.emit("changed")
            return False
        (picture, grid, stones, alone, whole) = laid
        self.__gaps = not whole
        slowly = alone is not None and Gtk.Settings.get_default()\
            .get_property("gtk-enable-animations")
        another = self.__grid[:2] != grid[:2]
        was = [count * self.__cell for count in self.__grid[:2]]
        (self.__picture, self.__grid) = (picture, grid)
        self.__picture_is = wanted
        self.__swap = now() if slowly else 0
        self.__swap_ms = OVER_MS if another else SWAP_MS
        self.__alone = (wanted, alone) if slowly and another else None
        if self.__to != PICTURE:
            (self.__zoom, self.__zoom_to) = (1, 1)
        self.__lay_stones(stones if slowly else alone or stones)
        # The window may be another one by now
        self.__stretch(False)
        # The middle of the picture stays where it is, also for somebody
        # who looks at a part of it from near
        for (i, before) in enumerate(was):
            if before:
                self.__pan[i] += (self.__grid[i] * self.__cell - before) / 2
        self.__hold_pan()
        self.__feel()
        self.__start()
        return False

    def __stretch(self, looked=True):
        """
            The picture fills the window, whatever window it was laid for:
            while an edge is pulled its stones are larger or smaller, and
            once the window rests it is laid anew
            @param looked as bool => it was seen before, as it was
        """
        (across, down, cell) = self.__grid
        if across and down:
            (x, y) = (self.__wide / 2, self.__high / 2)
            more = max(x / across, y / down) * 2 / cell
            self.__grid = (across, down, cell * more)
            if looked:
                # Whoever looks at a part of it from near goes on looking
                # at that part
                self.__pan = [(self.__pan[0] + x) * more - x,
                              (self.__pan[1] + y) * more - y]
                self.__hold_pan()

    def __on_still(self):
        """
            The window's size has stood still for a moment
        """
        self.__still_id = None
        if self.__active and PICTURE in (self.__to, self.__waits):
            self.__compose()
        return False

    def __on_map(self, *ignore):
        """
            It is seen again: a song may have changed meanwhile
        """
        if self.__active and self.__stones is not None and\
                PICTURE in (self.__to, self.__waits):
            self.__compose()

    def __hold_pan(self):
        """
            Never look beside the picture
        """
        (w, h) = (self.__wide, self.__high)
        (across, down, cell) = self.__grid
        for (i, (whole, seen)) in enumerate(((across * self.__cell, w),
                                             (down * self.__cell, h))):
            self.__pan[i] = (whole - seen) / 2 if whole <= seen + 1 or\
                self.__zoom <= 1.001 else\
                max(0, min(whole - seen, self.__pan[i]))

#######################
# PRIVATE: SIDEWAYS   #
#######################
    def __in_side(self, scrolled, rows=None):
        """
            Never look beyond the ends
            @param scrolled as float
            @param rows as int
            @return float
        """
        (w, h) = (self.__wide, self.__high)
        rows = rows or self.__rows_to or 1
        long = columns_of(self.__real, rows) * h / rows
        if long <= w:
            return (long - w) / 2
        return max(0, min(long - w, scrolled))

    @property
    def __middle(self):
        """
            The cover nearest to the middle of the window: sideways, or in
            the sphere
            @return int
        """
        if self.__to == SIDE:
            rows = self.__rows_to
            column = int((self.__side + self.__wide / 2) /
                         (self.__high / rows))
            return max(0, min(self.__real - 1, column * rows + rows // 2))
        (best, nearest) = (-2, 0)
        for stone in range(len(self.__stones)):
            i = int(self.__stones.loose[stone * LOOSE])
            (lon, lat) = self.__stones.fixed[stone * 16 + 2:stone * 16 + 4]
            near = sin(lat) * sin(self.__pitch) +\
                cos(lat) * cos(self.__pitch) * cos(lon - self.__yaw)
            if near > best and i < self.__real:
                (best, nearest) = (near, i)
        return nearest

    @property
    def __most_rows(self):
        """
            So many that the covers still reach from edge to edge
            @return int
        """
        return max(2, min(24, int(sqrt(self.__real * self.__high /
                                       self.__wide))))

    def __side_for(self, i, rows=None):
        """
            Where to look to have a cover in the middle
            @param i as int
            @param rows as int
            @return float
        """
        rows = rows or self.__rows_to or 1
        pitch = self.__high / rows
        return self.__in_side((i // rows + 0.5) * pitch -
                              self.__wide / 2, rows)

    def __set_rows(self, rows):
        """
            More rows, or fewer: the covers in the middle stay there
            @param rows as int
        """
        rows = max(2, min(self.__most_rows, rows))
        if rows == self.__rows_to:
            return
        (w, h) = (self.__wide, self.__high)
        middle = (self.__side + w / 2) / (h / self.__rows_to) *\
            self.__rows_to
        self.__side_from = self.__side
        self.__rows = self.__rows_to
        self.__rows_to = rows
        self.__rows_since = now()
        self.__side_to = None
        self.__side_speed = 0
        self.__side = self.__in_side(middle / rows * h / rows - w / 2, rows)

#######################
# PRIVATE: THE SPHERE #
#######################
    def __place_of_playing(self):
        """
            Which way to look to see what plays
            @return (float, float)
        """
        return (0, 0) if self.__playing is None else\
            self.__place_of(self.__playing)

    def __place_of(self, i):
        """
            Which way to look to see a cover
            @param i as int
            @return (float, float)
        """
        stone = self.__stones.of[i][0]
        (yaw, pitch) = self.__stones.fixed[stone * 16 + 2:stone * 16 + 4]
        # The short way round
        while yaw - self.__yaw > pi:
            yaw -= 2 * pi
        while yaw - self.__yaw < -pi:
            yaw += 2 * pi
        return (yaw, self.__tilt(pitch))

    @property
    def __near(self):
        """
            How near one comes: as large as covers get on the wall, if they
            are as large everywhere
            @return float => degrees, up and down
        """
        return min(NEAR, self.__view_for(LARGE * 1.1)) if self.is_one_size\
            else NEAR

    @property
    def __far(self):
        """
            How much can be seen of the sphere at most: with few covers not
            the dark above and below them
            @return float => degrees, up and down
        """
        return min(FAR, degrees(2 * self.__reach) * 0.92)

    def __see(self, view):
        """
            Come nearer in the sphere, or go back
            @param view as float => degrees
        """
        self.__view_to = self.__wished = max(self.__near, min(
            self.__far, view))

    def __tilt(self, pitch):
        """
            As far as one can look up or down while covers fill the window
            @param pitch as float => radians
            @return float
        """
        most = 1.45 if self.__reach > 1.5 else max(
            0, self.__reach * 0.95 - radians(self.__view_to) / 2)
        return max(-most, min(most, pitch))

    def __look(self):
        return turned(self.__yaw, self.__pitch)

    def __focal(self):
        return 1 / tan(radians(self.__view) / 2)

#######################
# PRIVATE: MOVEMENT   #
#######################
    def __start(self):
        if self.__tick_id is None and self.__active:
            self.__last_tick = now()
            self.__tick_id = self.add_tick_callback(self.__on_tick)

    def __on_tick(self, *ignore):
        """
            One picture of the movement
            @return bool
        """
        time = now()
        passed = min(64, time - self.__last_tick)
        self.__last_tick = time
        if self.__scene is None or self.__stones is None:
            self.__tick_id = None
            return False
        busy = bool(self.__loader.ready)
        self.__take_pictures(time)
        for (coming, values, long) in (
                (self.__coming, self.__shown, 260),
                (self.__sharpening, self.__fine, 200)):
            for (i, since) in list(coming.items()):
                values[i] = min(1.0, (time - since) / long)
                self.__dress(i)
                if values[i] >= 1:
                    del coming[i]
            busy = busy or bool(coming)
        waits = self.__set_out(time)
        if self.__from != self.__to:
            if time - self.__since >= FLY_MS:
                self.__from = self.__to
                self.__want_fine()
                if self.__to == WALL:
                    self.__tick_id = None
                    self.__leave(True)
                    return False
            busy = True
        if self.__swap:
            if time - self.__swap >= self.__swap_ms:
                self.__swap = 0
                if self.__alone is not None:
                    # The new picture is whole: the old one under it goes
                    (alone, self.__alone) = (self.__alone, None)
                    if self.__picture_is == alone[0]:
                        self.__lay_stones(alone[1])
            busy = True
        busy = self.__move(time, passed) or busy
        for (stone, move) in list(self.__grows.items()):
            (start, end, since) = move
            t = (time - since) / GROW_MS
            self.__stones.loose[stone * LOOSE + 3] = start + (
                end - start) * ease(t)
            self.__soil(stone, stone)
            if t >= 1 and end == 0:
                del self.__grows[stone]
            busy = busy or t < 1
        draws = busy or self.__dirty is not None or bool(self.__scene_top)
        if self.__dirty is not None:
            self.__screen.current()
            self.__scene.change_stones(
                self.__stones.loose, self.__dirty[0],
                self.__dirty[1] - self.__dirty[0] + 1)
            self.__dirty = None
        self.__scene_top = [self.__stones.one(s) for s in self.__grows]
        if self.__waits is None and (time - self.__fine_since > 110 or
                                     not busy):
            self.__fine_since = time
            self.__want_fine()
        if draws or not waits:
            self.__screen.again()
            self.__words.queue_draw()
        if not busy and not waits:
            self.__tick_id = None
        return busy or waits

    def __set_out(self, time):
        """
            Begin the flight once everything needed for it is here
            @param time as float
            @return bool => True while it waits
        """
        if self.__waits is None:
            return False
        waited = time - self.__waits_since
        if self.__waits == PICTURE and (
                not self.__picture or
                self.__picture_of[0] != self.__page):
            return True
        if self.__to == WALL and waited < 450:
            # The covers on the wall are sharp: so must these be
            seen = self.__seen(WALL)
            self.__want_fine_now(seen)
            if sum(1 for i in seen if self.__fine[i] >= 1 or
                   i in self.__none) < len(seen) * 0.95:
                return True
        (self.__from, self.__to) = (self.__to, self.__waits)
        self.__waits = None
        self.__since = time - (FLY_MS if self.__at_once else 0)
        self.__set_hover(None)
        self.__appear()
        self.emit("changed")
        return True

    def __want_fine_now(self, seen):
        wanted = [i for i in seen if i not in self.__slots and
                  i not in self.__none]
        if set(wanted) != self.__asked:
            self.__asked = set(wanted)
            self.__loader.want(fine=[(self.__page, i, self.__keys[i],
                                      self.__tiles[i])
                                     for i in reversed(wanted)])

    def __move(self, time, passed):
        """
            Glide, spin on, zoom
            @param time as float
            @param passed as float => ms since the last time
            @return bool => True if something still moves
        """
        busy = False
        soon = 1 - exp(-passed / 90)
        later = exp(-passed / 420)
        if self.__rows_since:
            if time - self.__rows_since >= ROWS_MS:
                self.__rows_since = 0
                self.__rows = self.__rows_to
            busy = True
        if self.__side_to is not None:
            left = self.__side_to - self.__side
            self.__side += left * soon
            if abs(left) < 0.4:
                (self.__side, self.__side_to) = (self.__side_to, None)
            busy = True
        elif self.__side_speed:
            at = self.__in_side(self.__side + self.__side_speed * passed)
            stopped = abs(at - self.__side) < 0.02
            self.__side = at
            self.__side_speed = 0 if stopped or abs(
                self.__side_speed) < 0.02 else self.__side_speed * later
            busy = True
        if self.__turn_to is not None:
            slow = 1 - exp(-passed / 260)
            (dx, dy) = (self.__turn_to[0] - self.__yaw,
                        self.__turn_to[1] - self.__pitch)
            self.__yaw += dx * slow
            self.__pitch += dy * slow
            if abs(dx) + abs(dy) < 0.0008:
                self.__turn_to = None
            busy = True
        elif self.__turn_speed != (0, 0):
            (sx, sy) = self.__turn_speed
            self.__turn(sx * passed, sy * passed)
            (sx, sy) = (sx * later, sy * later)
            self.__turn_speed = (sx, sy) if abs(sx) + abs(sy) > 0.00002\
                else (0, 0)
            busy = True
        left = self.__view_to - self.__view
        if left:
            self.__view = self.__view_to if abs(left) < 0.03 else\
                self.__view + left * soon
            self.__pitch = self.__tilt(self.__pitch)
            busy = True
        if self.__to == SPHERE:
            # The eye leans a little to where the mouse is
            (w, h) = (self.__wide, self.__high)
            (x, y) = self.__pointer or (w / 2, h / 2)
            for (i, wanted) in enumerate(((x / w - 0.5) * 0.16,
                                          (0.5 - y / h) * 0.12)):
                left = wanted - self.__lean[i]
                if abs(left) > 0.0004:
                    self.__lean[i] += left * (1 - exp(-passed / 240))
                    busy = True
        left = log(self.__zoom_to / self.__zoom)
        if left:
            old = self.__cell
            self.__zoom = self.__zoom_to if abs(left) < 0.002 else\
                self.__zoom * exp(left * soon)
            (x, y) = self.__anchor or (self.__wide / 2, self.__high / 2)
            if old:
                more = self.__cell / old
                self.__pan = [(self.__pan[0] + x) * more - x,
                              (self.__pan[1] + y) * more - y]
            self.__hold_pan()
            busy = True
        if self.__pan_speed != (0, 0):
            (sx, sy) = self.__pan_speed
            self.__pan[0] += sx * passed
            self.__pan[1] += sy * passed
            self.__hold_pan()
            (sx, sy) = (sx * later, sy * later)
            self.__pan_speed = (sx, sy) if abs(sx) + abs(sy) > 0.02\
                else (0, 0)
            busy = True
        if busy:
            self.__feel()
        return busy

    def __feel(self):
        """
            See which cover came to lie under the mouse
        """
        if self.__press is None and self.__pointer is not None and\
                self.__from == self.__to:
            self.__set_hover(self.__under(*self.__pointer))

    def __turn(self, x, y):
        """
            Turn the sphere
            @param x as float => radians
            @param y as float
        """
        self.__yaw += x
        self.__pitch = self.__tilt(self.__pitch + y)

#######################
# PRIVATE: DRAWING    #
#######################
    def __draw(self, w, h):
        """
            Tell the chip where everything is
            @param w as int => px
            @param h as int
        """
        if self.__scene is None or self.__stones is None or not self.__tiles:
            return
        scale = w / self.__wide
        time = now()
        far = 0 if self.__from == self.__to else\
            min(1, (time - self.__since) / FLY_MS)
        focals = (FOCAL, FOCAL, self.__focal(), FOCAL)
        t = far * far * (3 - 2 * far)
        focal = focals[self.__from] + (focals[self.__to] -
                                       focals[self.__from]) * t
        (across, pitch, top, left) = self.__canvas.grid
        rows = self.__rows or 1
        side = (rows, h / rows, (self.__side_from if self.__rows_since else
                                 self.__side) * scale, 0)
        side_to = (self.__rows_to or 1, h / (self.__rows_to or 1),
                   self.__side * scale, 0)
        cell = self.__cell * scale
        # Near, the stones are covers; far, they are one picture
        alone = max(0, min(1, (cell - 34) / 70))
        shapes = (self.__from, self.__to)
        self.__scene.set_top(self.__scene_top)
        self.__scene.draw(w, h, {
            "uSize": (w, h, REST, GROWS),
            "uShape": (self.__from, self.__to, far, focal),
            "uFocal": focals,
            "uWall": (across, pitch * scale, top * scale, left * scale),
            "uSide": side, "uSideTo": side_to,
            "uTurn": (min(1, (time - self.__rows_since) / ROWS_MS)
                      if self.__rows_since else 1, self.__sphere.step,
                      alone if PICTURE in shapes else 1, 0),
            "uLean": (*self.__lean, 0, 0.45),
            "uPicture": (cell, self.__pan[0] * scale, self.__pan[1] * scale,
                         0.66 * (1 - alone)),
            "uSwap": (min(1, (time - self.__swap) / self.__swap_ms)
                      if self.__swap else 1, alone, 0, 0),
        }, self.__look())

    def __on_draw_words(self, widget, cr):
        """
            The name of the cover under the mouse
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        if self.__hover is None or self.__from != self.__to:
            return
        shown = self.__stones.loose[self.__hover * LOOSE + 3]
        spot = self.__spot(self.__hover)
        if spot is None or shown < 0.05:
            return
        (x, y, half) = spot
        i = int(self.__stones.loose[self.__hover * LOOSE])
        tile = self.__tiles[i]
        if tile.kind == "mark":
            return
        (w, h) = (self.__wide, self.__high)
        lines = []
        for (text, size, color) in ((tile.name, 14, TEXT),
                                    (tile.artists, 12, TEXT2)):
            if text:
                layout = widget.create_pango_layout(text)
                font = Pango.FontDescription("Ubuntu, sans-serif")
                font.set_absolute_size(size * Pango.SCALE)
                layout.set_font_description(font)
                layout.set_ellipsize(Pango.EllipsizeMode.END)
                layout.set_width(int(min(340, layout.get_pixel_size()[0] + 2)
                                     * Pango.SCALE))
                lines.append((layout, color, *layout.get_pixel_size()))
        if not lines:
            return
        wide = max(line[2] for line in lines) + 24
        high = sum(line[3] for line in lines) + 15
        left = max(8, min(w - wide - 8, x - wide / 2))
        top = y + half + 9
        if top + high > h - 8:
            top = y - half - high - 9
        top = max(8, min(h - high - 8, top))
        rounded(cr, left, top, wide, high, 5)
        cr.set_source_rgba(*rgb("#14161a"), 0.93 * shown)
        cr.fill()
        top += 7
        for (layout, color, lw, lh) in lines:
            cr.move_to(left + (wide - lw) / 2, top)
            cr.set_source_rgba(*rgb(color), shown)
            PangoCairo.show_layout(cr, layout)
            top += lh + 1

    def __spot(self, stone):
        """
            Where a stone is seen
            @param stone as int
            @return (float, float, float)/None => middle, half its side
        """
        (w, h) = (self.__wide, self.__high)
        grow = 1 + GROWS * self.__stones.loose[stone * LOOSE + 3]
        if self.__to == SIDE:
            (i, pitch) = (int(self.__stones.loose[stone * LOOSE]),
                          h / self.__rows_to)
            return ((i // self.__rows_to + 0.5) * pitch - self.__side,
                    (i % self.__rows_to + 0.5) * pitch,
                    pitch * REST / 2 * grow)
        elif self.__to == SPHERE:
            (lon, lat) = self.__stones.fixed[stone * 16 + 2:stone * 16 + 4]
            (x, y, far) = seen_at(lon, lat, w, h, self.__focal(),
                                  self.__look(), (*self.__lean, 0))
            if far <= 0.05:
                return None
            return (x, y, tan(self.__sphere.step / 2) * REST * grow /
                    max(0.05, far - 0.1) * self.__focal() * h / 2)
        elif self.__to == PICTURE:
            (cx, cy) = self.__stones.fixed[stone * 16 + 6:stone * 16 + 8]
            cell = self.__cell
            return ((cx + 0.5) * cell - self.__pan[0],
                    (cy + 0.5) * cell - self.__pan[1],
                    max(cell / 2 * grow, 75 * self.__stones.loose[
                        stone * LOOSE + 3]))
        return None

#######################
# PRIVATE: THE MOUSE  #
#######################
    def __under(self, x, y):
        """
            Which stone is seen there. A thin letter is a strip at the right
            of its place, and the ground beside it is nobody's
            @param x as float
            @param y as float
            @return int/None
        """
        stone = self.__placed(x, y)
        if stone is None or self.__canvas.square or self.__to == PICTURE or\
                self.__tile(stone).kind != "mark":
            return stone
        spot = self.__spot(stone)
        if spot is not None and x < spot[0] + spot[2] * (1 - 2 * THIN) - 5:
            return None
        return stone

    def __placed(self, x, y):
        """
            Which stone has its place there
            @param x as float
            @param y as float
            @return int/None
        """
        (w, h) = (self.__wide, self.__high)
        if self.__stones is None or self.__from != self.__to:
            return None
        if self.__to == SIDE:
            i = at_side(x, y, self.__rows_to, h / self.__rows_to,
                        self.__side, 0, self.__real, REST)
            return None if i is None else self.__stones.of[i][0]
        elif self.__to == SPHERE:
            rank = self.__sphere.at(*looked_at(
                x, y, w, h, self.__focal(), self.__look(),
                (*self.__lean, 0)), REST)
            return self.__stones.at_place.get(rank)
        elif self.__to == PICTURE and self.__cell:
            return self.__stones.in_cell.get((
                int((x + self.__pan[0]) // self.__cell),
                int((y + self.__pan[1]) // self.__cell)))
        return None

    def __set_hover(self, stone):
        """
            The mouse is over another cover
            @param stone as int/None
        """
        if stone == self.__hover:
            return
        time = now()
        for (s, end) in ((self.__hover, 0), (stone, 1)):
            if s is not None:
                self.__grows[s] = (
                    self.__stones.loose[s * LOOSE + 3], end, time)
        self.__hover = stone
        window = self.__screen.get_window()
        if window is not None:
            window.set_cursor(Gdk.Cursor.new_from_name(
                self.get_display(), "pointer")
                if stone is not None and self.__press is None else None)
        self.__start()

    def __on_motion(self, widget, event):
        self.__pointer = (event.x, event.y)
        if self.__press is None:
            self.__set_hover(self.__under(event.x, event.y))
            if self.__to == SPHERE:
                self.__start()
            return
        (x, y, moved, lx, ly) = self.__press
        if not moved and abs(event.x - x) + abs(event.y - y) < CLICK:
            return
        if not moved:
            self.__set_hover(None)
            window = widget.get_window()
            if window is not None:
                window.set_cursor(Gdk.Cursor.new_from_name(
                    self.get_display(), "grabbing"))
        (dx, dy) = (event.x - lx, event.y - ly)
        self.__press = (x, y, True, event.x, event.y)
        self.__trail.append((now(), event.x, event.y))
        del self.__trail[:-12]
        self.__touched = now()
        self.__strayed = True
        if self.__to == SIDE:
            self.__side = self.__in_side(self.__side - dx)
        elif self.__to == SPHERE:
            much = 2 / self.__high / self.__focal()
            self.__turn(-dx * much / max(0.35, cos(self.__pitch)), dy * much)
        elif self.__to == PICTURE:
            self.__pan[0] -= dx
            self.__pan[1] -= dy
            self.__hold_pan()
        self.__start()

    def __on_leave(self, widget, event):
        if self.__press is None:
            self.__pointer = None
            self.__set_hover(None)
            self.__start()

    def __on_press(self, widget, event):
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        self.__touched = now()
        self.__side_speed = 0
        self.__side_to = self.__turn_to = None
        self.__turn_speed = self.__pan_speed = (0, 0)
        if event.button == 3:
            stone = self.__under(event.x, event.y)
            if stone is not None and self.__tile(stone).kind != "mark":
                self.emit("menu", self.__tile(stone), None)
            return True
        if event.button != 1:
            return False
        self.__press = (event.x, event.y, False, event.x, event.y)
        self.__trail = [(now(), event.x, event.y)]
        return True

    def __on_release(self, widget, event):
        if event.button != 1 or self.__press is None:
            return False
        moved = self.__press[2]
        self.__press = None
        self.__touched = now()
        window = widget.get_window()
        if window is not None:
            window.set_cursor(None)
        stone = self.__under(event.x, event.y)
        if moved:
            self.__spin_on(event)
            return True
        if stone is None:
            return True
        tile = self.__tile(stone)
        if tile.kind == "mark":
            self.emit("mark", tile)
        elif tile.kind == "artist":
            self.emit("artist", tile.name)
        elif int(self.__stones.loose[stone * LOOSE]) == self.__playing:
            self.emit("pause")
        else:
            self.emit("play", tile, 0)
        return True

    def __spin_on(self, event):
        """
            Let go while it moves: it goes on by itself, slower and slower
            @param event as Gdk.EventButton
        """
        time = now()
        trail = [t for t in self.__trail if time - t[0] < 110]
        if len(trail) < 3:
            # A slow window hears of fewer steps
            trail = [t for t in self.__trail[-3:] if time - t[0] < 500]
        if len(trail) < 2:
            return
        long = max(8, trail[-1][0] - trail[0][0])
        if time - trail[-1][0] > max(70, 2.5 * long / (len(trail) - 1)):
            # It was held still before it was let go
            return
        (vx, vy) = ((trail[-1][1] - trail[0][1]) / long,
                    (trail[-1][2] - trail[0][2]) / long)
        if self.__to == SIDE:
            self.__side_speed = -vx
        elif self.__to == SPHERE:
            much = 2 / self.__high / self.__focal()
            self.__turn_speed = (-vx * much / max(0.35, cos(self.__pitch)),
                                 vy * much)
        elif self.__to == PICTURE:
            self.__pan_speed = (-vx, -vy)
        self.__start()

    def __on_scroll(self, widget, event):
        self.turn_wheel(event, event.x, event.y)
        return True

    def __zoom_at(self, x, y, much):
        """
            Come nearer to a point of the picture, or go back from it
            @param x as float/None => None for the middle
            @param y as float/None
            @param much as float
        """
        self.__anchor = None if x is None else (x, y)
        self.__pan_speed = (0, 0)
        self.__zoom_to = max(1, min(self.__most_zoom, self.__zoom_to * much))
        self.emit("changed")
        self.__start()

    def __on_pinch_begin(self, gesture, sequence):
        self.__pinched = (self.__view_to, self.__zoom_to, self.__rows_to)
        self.__press = None

    def __on_pinch(self, gesture, much):
        """
            Two fingers, further apart or closer
            @param gesture as Gtk.GestureZoom
            @param much as float
        """
        (view, zoom, rows) = self.__pinched
        (found, x, y) = gesture.get_bounding_box_center()
        self.__touched = now()
        if self.__to == SPHERE:
            self.__see(view / much)
        elif self.__to == PICTURE:
            self.__anchor = (x, y) if found else None
            self.__zoom_to = max(1, min(self.__most_zoom, zoom * much))
        elif self.__to == SIDE:
            self.__set_rows(round(rows / much))
        self.__keep_size()
        self.emit("changed")
        self.__start()

    def __tile(self, stone):
        return self.__tiles[int(self.__stones.loose[stone * LOOSE])]

    def __on_size(self, widget, allocation):
        """
            The window has another size
        """
        if not self.__active or self.__stones is None or\
                allocation.width < 50 or\
                (allocation.width, allocation.height) ==\
                (self.__wide, self.__high):
            return
        (self.__wide, self.__high) = (allocation.width, allocation.height)
        if self.__to in (SIDE, SPHERE):
            self.__take_size(self.__to)
        self.__side = self.__in_side(self.__side)
        # The picture that is there is stretched for as long as sizes keep
        # coming: laying one for each of them is what made a pulled window
        # slow, and took hundreds of megabytes
        self.__stretch()
        if PICTURE in (self.__to, self.__waits):
            if self.__still_id is not None:
                GLib.source_remove(self.__still_id)
            self.__still_id = GLib.timeout_add(STILL, self.__on_still)
        self.__start()


class Corner(Gtk.Revealer):
    """
        The tool in the lower right corner: how the covers hang, how large
        they are, and in which order. It stands at the right edge; beside a
        line that stands there itself it lies along the bottom. An arrow
        folds it into one small button that shows how the covers hang, and
        it stays as somebody left it
    """
    __gsignals__ = {
        # "wall", "shelves", or an order
        "wanted": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, space, canvas):
        """
            Init corner
            @param space as Space
            @param canvas as WallCanvas
        """
        Gtk.Revealer.__init__(self)
        self.__space = space
        self.__canvas = canvas
        self.__quiet = False
        self.__lies = False
        # The keyboard asked for it while it was folded: only for so long
        self.__lent = False
        self.set_transition_duration(180)
        self.__order = None
        self.__orders = ()
        self.__shelved = None
        self.__box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        self.__box.get_style_context().add_class("corner")
        # In a low window it stands in two columns
        self.__ends = []
        self.__parts = [Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
                        for i in range(2)]
        for part in self.__parts:
            self.__box.add(part)
        (box, rest) = self.__parts
        self.__buttons = {}
        for (name, tip) in (
                ("wall", "The wall"),
                ("shelves", "Shelves: up and down, and each one sideways"),
                ("side", "Sideways: drag it left and right"),
                ("sphere", "All around you: drag to turn it"),
                ("picture", "One big picture: what plays, made of all "
                            "covers")):
            button = IconButton(self.__icon_of(name), tip, 20, chosen=True)
            button.connect("clicked", self.__on_clicked, name)
            box.add(button)
            self.__buttons[name] = button
        self.__scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL,
                                                0, 1, 0.02)
        self.__scale.set_draw_value(False)
        self.__scale.set_tooltip_text("Large covers, or many")
        self.__scale.get_accessible().set_name("How many covers")
        self.__scale.get_style_context().add_class("volume")
        self.__scale.connect("value-changed", self.__on_scale)
        self.__scale.connect("button-release-event", lambda *x:
                             GLib.idle_add(self.__on_scaled) and False)
        def draw(image, *ignore):
            # Anew on a screen of another fineness, like every other icon
            image.set_from_surface(icon(image.get_name(), 18, TEXT2,
                                        image.get_scale_factor()))
        for part in ("few", self.__scale, "many"):
            if isinstance(part, str):
                part = Gtk.Image(name=part)
                part.connect("notify::scale-factor", draw)
                draw(part)
                part.set_no_show_all(True)
                part.show()
                self.__ends.append(part)
            rest.add(part)
        # By name and by date, one beside the other: the one that counts is
        # light, and pressed again it turns round
        self.__ways = []
        for way in WAYS:
            button = IconButton(way[0], "Sort: " + SAYS[way[0]], 20,
                                chosen=True)
            button.connect("clicked", self.__on_way, way)
            rest.add(button)
            self.__ways.append((way, button))
        # The wall once more, in columns: a page of its own
        self.equalizer = IconButton("equalizer", "Equalizer", 20)
        self.equalizer.connect("clicked",
                               lambda x: self.emit("wanted", "equalizer"))
        rest.add(self.equalizer)
        self.__fold = IconButton("down", "Fold this away", 20)
        self.__fold.connect("clicked", lambda x: self.fold(True))
        rest.add(self.__fold)
        self.add(self.__box)
        self.__box.show_all()
        # What is left of it, for the window to lay in the same corner
        self.handle = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        self.handle.get_style_context().add_class("corner")
        self.handle.get_style_context().add_class("folded")
        self.__unfold = IconButton("shape-wall", "Layouts, size and order",
                                   20)
        self.__unfold.connect("clicked", lambda x: self.fold(False))
        self.__unfold.show()
        self.handle.add(self.__unfold)
        for widget in (self, self.handle):
            widget.set_halign(Gtk.Align.END)
            widget.set_valign(Gtk.Align.END)
            # Clear of the scrollbar
            widget.set_margin_end(14)
            widget.set_margin_bottom(14)
            # Out of sight it takes no part in the window's sums
            widget.set_no_show_all(True)
        # The mouse rests here after a press on a button: the wheel goes on
        # working. Over the slider it moves the slider
        self.add_events(Gdk.EventMask.SCROLL_MASK |
                        Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.connect("scroll-event", self.__on_scroll)
        self.connect("notify::child-revealed", self.__on_revealed)
        self.connect("parent-set", self.__on_parent)
        self.__around = None
        space.connect("changed", lambda x: self.update())
        self.lie(False)

    def lie(self, yes):
        """
            Along the bottom, or at the right edge
            @param yes as bool
        """
        self.__lies = yes
        along = Gtk.Orientation.HORIZONTAL if yes else\
            Gtk.Orientation.VERTICAL
        self.set_transition_type(
            Gtk.RevealerTransitionType.SLIDE_LEFT if yes else
            Gtk.RevealerTransitionType.SLIDE_UP)
        self.__box.set_orientation(along)
        for part in self.__parts:
            part.set_orientation(along)
            part.set_halign(Gtk.Align.END)
            part.set_valign(Gtk.Align.END)
        self.__scale.set_orientation(along)
        self.__scale.set_halign(Gtk.Align.CENTER)
        self.__scale.set_valign(Gtk.Align.CENTER)
        (far, near) = (0, 4) if yes else (4, 0)
        self.__scale.set_margin_top(far)
        self.__scale.set_margin_bottom(far)
        self.__scale.set_margin_start(near)
        self.__scale.set_margin_end(near)
        for part in self.__ends:
            part.set_margin_top(0 if yes else 6)
            part.set_margin_bottom(0 if yes else 4)
            part.set_margin_start(6 if yes else 0)
            part.set_margin_end(4 if yes else 0)
        self.__fold.set_icon("forward" if yes else "down")
        context = self.__box.get_style_context()
        (context.add_class if yes else context.remove_class)("lies")
        self.update()

    @property
    def is_folded(self):
        """
            True if only its small button is left
            @return bool
        """
        return App().settings.get_value("tool-folded").get_boolean() and\
            not self.__lent

    def fold(self, yes):
        """
            Fold it away, or open it
            @param yes as bool
        """
        self.__lent = False
        App().settings.set_value("tool-folded", GLib.Variant("b", yes))
        self.__give_keys_back()
        self.wake()

    def point_out(self, keys):
        """
            Somebody asks where this is: it opens, and a ring of light around
            it goes out
            @param keys as bool => they came with the keyboard: it goes along
        """
        self.fold(False)
        context = self.__box.get_style_context()
        context.add_class("here")
        GLib.timeout_add(2500, lambda: context.remove_class("here"))
        if keys:
            self.take_keys()

    def show_order(self, order, orders, shelved):
        """
            Say how the page is sorted
            @param order as str/None => None: it can't be
            @param orders as (str) => what this page offers
            @param shelved as bool
        """
        (self.__order, self.__orders, self.__shelved) = (order, orders,
                                                         shelved)
        self.update()

    def __icon_of(self, name):
        return name if name == "shelves" else "shape-" + name

    def __on_way(self, button, way):
        both = [o for o in way if o in self.__orders]
        if self.__order in both:
            self.emit("wanted", both[(both.index(self.__order) + 1) %
                                     len(both)])
        elif both:
            self.emit("wanted", both[0])

    def update(self):
        """
            Show which shape it is, how many covers, and their order
        """
        shape = self.__space.shape
        for (name, button) in self.__buttons.items():
            button.set_on(name == shape and not (
                name == "wall" and self.__shelved) or
                name == "shelves" and shape == "wall" and
                bool(self.__shelved))
            if button.is_on:
                self.__unfold.set_icon(self.__icon_of(name))
        self.__buttons["shelves"].set_visible(self.__order is not None)
        for (way, button) in self.__ways:
            both = [o for o in way if o in self.__orders]
            button.set_visible(self.__order is not None and bool(both))
            if both:
                here = self.__order in both
                button.set_icon(self.__order if here else both[0])
                button.set_on(here)
                says = "Sorted: %s%s" % (
                    SAYS[self.__order], ". Press to turn it round"
                    if len(both) > 1 else "") if here else\
                    "Sort: " + SAYS[both[0]]
                button.set_tooltip_text(says)
                button.get_accessible().set_name(says)
        self.__quiet = True
        pitch = self.__pitch
        self.__scale.set_value(self.__space.size if pitch is None else
                               (LARGE - pitch) / (LARGE - SMALL))
        self.__quiet = False
        self.wake()

    @property
    def __pitch(self):
        """
            What the slider stands for: how large the covers are, wherever
            that is the same
            @return float/None => None: only this shape knows
        """
        if self.__space.shape == "wall" or not self.__space.is_shown and\
                self.__space.shape != "picture":
            return self.__canvas.wanted_pitch
        return self.__space.pitch if self.__space.is_one_size else None

    def wake(self):
        """
            Be there where a wall is, whole or folded
        """
        if self.__lent and not self.has_keys:
            self.__lent = False
        there = self.__space.is_usable
        folded = self.is_folded
        if not there or folded:
            if self.get_reveal_child():
                # Only a tool that is folded moves: another page is there
                # at once
                self.set_reveal_child(False)
            if not there or not self.get_mapped():
                self.hide()
        self.handle.set_visible(there and folded and not self.get_visible())
        if there and not folded:
            self.show()
            self.__fit()
            self.set_reveal_child(True)

    def __fit(self):
        """
            Whole, or in two columns, or without what isn't needed
        """
        over = self.get_parent()
        if over is None:
            return
        (wide, high) = (over.get_allocated_width() - 44,
                        over.get_allocated_height() - 44)
        for part in self.__ends:
            part.show()
        self.__pull(HIGH)
        if self.__lies:
            need = sum(part.get_preferred_width()[1]
                       for part in self.__parts)
            if 200 < wide < need:
                for part in self.__ends:
                    part.hide()
                self.__pull(max(40, HIGH - 60 - (need - wide)))
            return
        needs = [part.get_preferred_height()[1] for part in self.__parts]
        self.__box.set_orientation(Gtk.Orientation.HORIZONTAL if high <
                                   sum(needs) else Gtk.Orientation.VERTICAL)
        if high < max(needs):
            for part in self.__ends:
                part.hide()
            self.__pull(max(40, HIGH - 60 - (max(needs) - high)))

    def __on_parent(self, *ignore):
        """
            It lies over the wall: when that gets another size, it may not
            fit any more
        """
        over = self.get_parent()
        if over is None:
            return

        def on_size(widget, allocation):
            around = (allocation.width, allocation.height)
            if around != self.__around:
                self.__around = around
                GLib.idle_add(lambda: self.wake() and False)
        over.connect("size-allocate", on_size)

    def __pull(self, long):
        self.__scale.set_size_request(*((long, -1) if self.__lies else
                                        (-1, long)))

    def __on_revealed(self, *ignore):
        if not self.get_reveal_child():
            self.hide()
            self.wake()

    def __give_keys_back(self):
        """
            Whoever used the mouse here doesn't mean to go on with the
            keyboard
        """
        self.__canvas.grab_focus()
        return False

    def __on_scaled(self):
        # Where it could go no further the slider comes back to what is seen
        self.update()
        return self.__give_keys_back()

    def take_keys(self):
        """
            The keyboard asks for the tool: it opens, and its first button
            that is on has the keys. Tab goes on, Escape gives them back
        """
        self.__lent = App().settings.get_value("tool-folded").get_boolean()
        self.handle.hide()
        self.show()
        self.__fit()
        self.set_reveal_child(True)
        for button in self.__buttons.values():
            if button.is_on and button.get_visible():
                button.grab_focus()
                return

    @property
    def buttons(self):
        """
            For tests
            @return {str: IconButton}
        """
        return self.__buttons

    @property
    def scale(self):
        """
            For tests
            @return Gtk.Scale
        """
        return self.__scale

    @property
    def arrows(self):
        """
            For tests
            @return (IconButton, IconButton) => folds it, opens it
        """
        return (self.__fold, self.__unfold)

    @property
    def has_keys(self):
        """
            True if the keyboard is in here
            @return bool
        """
        focus = self.get_toplevel().get_focus()\
            if isinstance(self.get_toplevel(), Gtk.Window) else None
        return focus is not None and focus.is_ancestor(self)

    def __on_clicked(self, button, name):
        if name in ("wall", "shelves"):
            # The wall is hung first, so that the covers fly to where they
            # belong
            if self.__order is not None and\
                    (name == "shelves") != bool(self.__shelved):
                self.emit("wanted", name)
            if self.__space.shape != "wall":
                self.__space.set_shape("wall")
                App().settings.set_value("wall-shape",
                                         GLib.Variant("s", "wall"))
            self.update()
            return
        if self.__space.set_shape(name):
            App().settings.set_value("wall-shape", GLib.Variant("s", name))
        else:
            button.set_sensitive(False)
            button.set_tooltip_text("This computer can't draw that")
        self.update()

    def __on_scroll(self, widget, event):
        (self.__space if self.__space.is_shown else
         self.__canvas).turn_wheel(event)
        return True

    def __on_scale(self, scale):
        if self.__quiet:
            return
        value = scale.get_value()
        if self.__pitch is None:
            self.__space.set_size(value)
            return
        pitch = round((LARGE - value * (LARGE - SMALL)) / 2) * 2
        if self.__space.is_shown:
            self.__space.set_pitch(pitch)
            # As large as it could be made here, and no larger than a cover
            # ever hangs: sideways two rows in a high window are more
            pitch = round(max(110, min(420, self.__space.pitch)))
        else:
            self.__canvas.set_pitch(pitch)
        App().settings.set_value("cover-pitch", GLib.Variant("i", pitch))


def pyramid(pixbuf, side):
    """
        A picture and its smaller ones, for the chip
        @param pixbuf as GdkPixbuf.Pixbuf
        @param side as int
        @return [(int, int, bytes)] => side, channels, pixels
    """
    levels = []
    for s in levels_of(side):
        small = pixbuf.scale_simple(s, s, GdkPixbuf.InterpType.BILINEAR)
        levels.append((s, small.get_n_channels(), small.get_pixels()))
    return levels


def named(name, artists, side=320):
    """
        What hangs where there is no picture: the name, as on the wall
        @param name as str
        @param artists as str
        @param side as int
        @return GdkPixbuf.Pixbuf
    """
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, side, side)
    cr = cairo.Context(surface)
    cr.set_source_rgb(*accent.tile(name, "#202329"))
    cr.paint()
    top = side * 0.075
    # On a colour the name is the cover, as large as on the wall, or as
    # large as it is whole
    for (text, size, color) in ((name, 0.125, TEXT), (artists, 0.077, MAKER))\
            if accent.is_chosen else ((name, 0.092, TEXT),
                                      (artists, 0.075, TEXT2)):
        if not text or text == name and color != TEXT:
            continue
        layout = PangoCairo.create_layout(cr)
        font = Pango.FontDescription("Ubuntu, sans-serif")
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_width(int(side * 0.85 * Pango.SCALE))
        layout.set_height(int(side * 0.5 * Pango.SCALE))
        layout.set_text(text, -1)
        while True:
            font.set_absolute_size(side * size * Pango.SCALE)
            layout.set_font_description(font)
            if size <= 0.092 or not layout.is_ellipsized():
                break
            size = max(0.092, size * 0.93)
        cr.move_to(side * 0.075, top)
        cr.set_source_rgb(*rgb(color))
        PangoCairo.show_layout(cr, layout)
        top += layout.get_pixel_size()[1] + side * 0.03
    surface.flush()
    return Gdk.pixbuf_get_from_surface(surface, 0, 0, side, side)


def dark(side):
    """
        A stone without a picture
        @param side as int
        @return [(int, int, bytes)]
    """
    return [(s, 3, (bytes([32, 35, 41] * s) + b"\0" * (-3 * s % 4)) * s)
            for s in levels_of(side)]


def points(pixbuf, side):
    """
        A picture's few colours, red green blue
        @param pixbuf as GdkPixbuf.Pixbuf
        @param side as int
        @return bytes
    """
    small = pixbuf.scale_simple(side, side, GdkPixbuf.InterpType.BILINEAR)
    (data, stride, step) = (small.get_pixels(), small.get_rowstride(),
                            small.get_n_channels())
    return b"".join(data[y * stride + x * step:y * stride + x * step + 3]
                    for y in range(side) for x in range(side))
