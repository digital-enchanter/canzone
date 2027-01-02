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
from gi.repository import GLib

from threading import Thread

from lollypop.logger import Logger
from lollypop.wall_accent import brightness, named
from lollypop.wall_theme import GROUND, ease, now, rgb, tone

"""
    What lies behind the covers, over the whole window: one colour, or a
    diagonal from the upper left through a middle to the lower right. Always
    dark: the covers are the light. The phone has the same eight (Ground.kt)
"""

GROUNDS = (("black", "Black", (GROUND,)),
           ("night", "Night", ("#24396b", "#121833", "#07080f")),
           ("sea", "Sea", ("#14505a", "#0d2233", "#06090d")),
           ("moss", "Moss", ("#2a5038", "#11251d", "#070b09")),
           ("ember", "Ember", ("#6a3518", "#2a1413", "#0b0708")),
           ("rose", "Rose", ("#66264a", "#281327", "#0a070c")),
           ("plum", "Plum", ("#4a2a6b", "#1d1336", "#08070e")),
           # The colour of what plays, and it goes with the music
           ("cover", "The cover", ()))
SLOWLY = 900     # ms from one ground to the next
STILL = 150      # ms a size has to stand before a sheet is painted for it
PANEL = "#181a1d"    # the tool's panel as it lies on the black one


def colors_of(name, color=None):
    """
        The colours of a ground, as numbers from 0 to 255
        @param name as str => see GROUNDS
        @param color as str/None => of the cover that plays
        @return [(int, int, int)] => one, or three
    """
    colors = dict((g[0], g[2]) for g in GROUNDS).get(name, (GROUND,))
    if colors:
        return [tuple(round(v * 255) for v in rgb(c)) for c in colors]
    color = color or "#5a6472"
    return [tuple(round(v * 255) for v in tone(color, light, strength))
            for (light, strength) in ((.27, .5), (.125, .42), (.035, .3))]


def lightest(name, color=None):
    """
        The lightest that lies behind a button: the ground's upper left, or
        on a dark one the tool's panel. What is chosen has to be seen on it
        @param name as str => see GROUNDS
        @param color as str/None => of the cover that plays
        @return str
    """
    return max([named([v / 255 for v in c]) for c in colors_of(name, color)] +
               [PANEL], key=brightness)


def diagonal(colors, w, h):
    """
        A diagonal through three colours, soft where one part meets the next,
        with a grain of one shade, so that the dark shows no steps
        @param colors as [(int, int, int)]
        @param w as int => px
        @param h as int
        @return numpy array => h, w, 4: blue, green, red, -
    """
    import numpy
    x = numpy.linspace(0, 1, w, dtype=numpy.float32)[None, :]
    y = numpy.linspace(0, 1, h, dtype=numpy.float32)[:, None]
    t = (x + y) / 2 * (len(colors) - 1)
    part = numpy.clip(t.astype(numpy.int32), 0, len(colors) - 2)
    f = t - part
    f = f * f * (3 - 2 * f)
    chance = numpy.random.default_rng(11)
    grain = (chance.random((h, w), dtype=numpy.float32) -
             chance.random((h, w), dtype=numpy.float32))
    some = numpy.array(colors, dtype=numpy.float32)
    out = numpy.empty((h, w, 4), dtype=numpy.uint8)
    for (at, channel) in enumerate((2, 1, 0)):
        a = some[:, channel][part]
        b = some[:, channel][part + 1]
        out[:, :, at] = numpy.clip(numpy.rint(a + (b - a) * f + grain), 0,
                                   255)
    out[:, :, 3] = 255
    return out


class Ground:
    """
        Paints it under everything a widget holds
    """

    def __init__(self, widget, covers):
        """
            Init ground
            @param widget as Gtk.Widget => what holds the whole window
            @param covers as Covers => for the colour of what plays
        """
        self.__widget = widget
        self.__covers = covers
        self.__name = "black"
        self.__color = None
        self.__key = None
        # Who wants to know when the colour is another: callable => (str)
        self.on_color = None
        # What ought to lie there, and what does: (w, h, colours)
        self.__wanted = None
        self.__lies = None
        # One sheet is painted at a time, and none while sizes keep coming
        self.__painting = False
        self.__still_id = None
        self.__sheet = self.__before = None
        self.__since = 0
        self.__tick_id = None
        widget.connect("draw", self.__on_draw)
        widget.connect("size-allocate", lambda *x: self.__make())

    @property
    def name(self):
        """
            Which one it is
            @return str
        """
        return self.__name

    @property
    def color(self):
        """
            Of the cover that plays
            @return str/None
        """
        return self.__color

    def choose(self, name):
        """
            Another ground
            @param name as str => see GROUNDS
        """
        self.__name = name if name in [g[0] for g in GROUNDS] else "black"
        self.__make()

    def play(self, key):
        """
            Something else plays: its cover may be the ground
            @param key as str/None => of the cover
        """
        if key == self.__key:
            return
        self.__key = key

        def look():
            from lollypop.wall_covers import color_of
            try:
                cover = self.__covers.load(key, 64)
                color = color_of(cover) if cover is not None else None
            except Exception as e:
                Logger.warning("Ground::play(): %s", e)
                color = None
            GLib.idle_add(found, color)

        def found(color):
            if key == self.__key:
                # What has no cover keeps the light of the one before
                self.__color = color or self.__color
                if self.on_color is not None and self.__color is not None:
                    self.on_color(self.__color)
                if self.__name == "cover":
                    self.__make()
            return False
        if key is not None:
            Thread(target=look, daemon=True).start()

    def __make(self):
        """
            See to it that the sheet wanted lies there. It has the window's
            size, so that laying it down costs next to nothing, and it is
            painted beside the window's own work: a tenth of a second and
            more, and fifty bytes for every dot while it lasts. So while an
            edge is pulled, none is painted: the one that lies there is
            stretched, which shows the same colours in the same places
        """
        (w, h) = (self.__widget.get_allocated_width(),
                  self.__widget.get_allocated_height())
        colors = colors_of(self.__name, self.__color)
        wanted = (w, h, tuple(colors))
        if w < 50 or h < 50 or wanted == self.__wanted:
            return
        # Only the size is another, and these colours lie there already
        sized = self.__lies is not None and self.__lies[2] == wanted[2]
        self.__wanted = wanted
        if self.__still_id is not None:
            GLib.source_remove(self.__still_id)
            self.__still_id = None
        if len(colors) == 1:
            self.__lay(wanted, colors[0])
        elif sized:
            self.__still_id = GLib.timeout_add(STILL, self.__on_still)
        else:
            self.__paint()

    def __on_still(self):
        """
            The size has stood still for a moment
        """
        self.__still_id = None
        self.__paint()
        return False

    def __paint(self):
        """
            Paint the sheet wanted now, unless one is being painted: then
            that one ends first and starts the next. Whatever was wanted in
            between is given up
        """
        wanted = self.__wanted
        if self.__painting or wanted == self.__lies or len(wanted[2]) == 1:
            return
        self.__painting = True

        def paint():
            sheet = None
            try:
                sheet = diagonal(list(wanted[2]), wanted[0], wanted[1])
            except Exception as e:
                Logger.error("Ground::__paint(): %s", e)
            GLib.idle_add(painted, sheet)

        def painted(sheet):
            self.__painting = False
            # Of another size it still serves, stretched. Of other colours
            # it doesn't
            if sheet is not None and wanted[2] == self.__wanted[2]:
                self.__lay(wanted, sheet)
            if sheet is None or self.__still_id is not None:
                return False
            if self.__lies is not None and self.__lies[2] == self.__wanted[2]:
                # The window went on changing meanwhile: once it rests
                if self.__lies != self.__wanted:
                    self.__still_id = GLib.timeout_add(STILL,
                                                       self.__on_still)
            else:
                self.__paint()
            return False
        Thread(target=paint, daemon=True).start()

    def __lay(self, wanted, sheet):
        """
            It is painted
            @param wanted as (int, int, tuple) => what it was painted for
            @param sheet as (int, int, int)/numpy array
        """
        if not isinstance(sheet, tuple):
            (h, w) = sheet.shape[:2]
            surface = cairo.ImageSurface.create_for_data(
                sheet, cairo.FORMAT_RGB24, w, h, w * 4)
            # The array has to live as long as the surface
            sheet = (surface, sheet)
        settings = self.__widget.get_settings()
        if self.__lies is not None and self.__lies[2] != wanted[2]:
            # Other colours come out of the ones before
            self.__before = self.__sheet if settings.get_property(
                "gtk-enable-animations") else None
            self.__since = now()
        # The same colours in another size take the place of the sheet as it
        # is: a ground that is coming out of another goes on doing so
        self.__lies = wanted
        self.__sheet = sheet
        if self.__before is not None and self.__tick_id is None:
            self.__tick_id = self.__widget.add_tick_callback(self.__on_tick)
        self.__widget.queue_draw()

    def __on_tick(self, *ignore):
        self.__widget.queue_draw()
        if now() - self.__since < SLOWLY:
            return True
        self.__before = None
        self.__tick_id = None
        return False

    def __on_draw(self, widget, cr):
        """
            Lay it under everything
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        def paint(sheet, alpha):
            if sheet is None:
                sheet = colors_of("black")[0]
            if len(sheet) == 3:
                cr.set_source_rgba(*(v / 255 for v in sheet), alpha)
                cr.paint()
                return
            (w, h) = (widget.get_allocated_width(),
                      widget.get_allocated_height())
            surface = sheet[0]
            cr.save()
            # Through a sheet of its own: laid straight onto a window that has
            # an area of the graphics chip it wiped out, at scale 1, all that
            # was drawn after it
            cr.push_group()
            # While the window's edge is pulled the old one is stretched,
            # the quick way, and up to the very edge
            cr.scale(w / surface.get_width(), h / surface.get_height())
            cr.set_source_surface(surface, 0, 0)
            if (w, h) == (surface.get_width(), surface.get_height()):
                cr.get_source().set_filter(cairo.FILTER_NEAREST)
            else:
                cr.get_source().set_filter(cairo.FILTER_BILINEAR)
                cr.get_source().set_extend(cairo.EXTEND_PAD)
            cr.paint()
            cr.pop_group_to_source()
            cr.paint_with_alpha(alpha)
            cr.restore()
        t = ease(min(1, (now() - self.__since) / SLOWLY))
        if self.__before is not None and t < 1:
            paint(self.__before, 1)
            paint(self.__sheet, t)
        else:
            paint(self.__sheet, 1)
        return False
