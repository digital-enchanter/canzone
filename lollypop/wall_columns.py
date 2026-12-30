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
from gi.repository import Gdk, GLib, GObject, Gtk

from lollypop import wall_bands
from lollypop.define import App
from lollypop.logger import Logger
from lollypop.wall_bands import BANDS, EACH, EVEN, FLAT, HIGH, OWN, PRESETS
from lollypop.wall_covers import Cover
from lollypop.wall_ground import GROUNDS
from lollypop.wall_theme import ease, now, rgb, tone, wheel, wide, write

"""
    The equalizer: the wall itself, in eighteen columns of covers to pull up
    and down. Low sounds stand at the left, high ones at the right.
"""

SIDE = 28         # beside the outer columns
GAP = 6           # between covers
LOW = 34          # below the columns: what their pitch is called
ABOVE = 92        # above the highest column: the row with the ready ones
NAMES = (("Bass", 0), ("Voices", 6), ("Treble", 12))
RISE_MS = 260     # a column comes up, one a little after the other
AFTER_MS = 7
TURN_MS = 220     # from one ready one to the next
QUIET = 0.5       # how clearly the covers below the even line are seen
SAVE_MS = 250
CANDIDATES = 400


class Stand(Gtk.DrawingArea):
    """
        The eighteen columns
    """
    __gsignals__ = {
        # Somebody pulls: these are the loudnesses now
        "pulled": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, covers):
        """
            Init stand
            @param covers as Covers
        """
        Gtk.DrawingArea.__init__(self)
        self.gains = [0.0] * BANDS
        self.is_on = True
        # Whom each step of a movement is told, so that the sound goes along
        self.on_step = lambda gains: None
        self.__covers = covers
        self.__keys = []
        # Covers as small as they hang here. The wall's own are far larger,
        # and on a fine screen it keeps fewer of them than there is room for
        self.__small = {}
        self.__shown = [0.0] * BANDS
        self.__turn = None            # (when it began, from where)
        self.__risen = 0              # when the columns began to come up
        self.__waits = False          # they come up once they are drawn
        self.__ticking = None
        self.__pull = None            # (band, y, the loudnesses then)
        self.__held = None
        self.__drawn = [None] * BANDS
        self.__signs = [None] * BANDS
        self.__laying = None
        self.__room = None
        self.set_can_focus(True)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.get_accessible().set_name("Equalizer")
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK |
                        Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK |
                        Gdk.EventMask.SCROLL_MASK |
                        Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.connect("draw", self.__on_draw)
        self.connect("button-press-event", self.__on_press)
        self.connect("button-release-event", self.__on_release)
        self.connect("motion-notify-event", self.__on_motion)
        self.connect("leave-notify-event", self.__on_leave)
        self.connect("scroll-event", self.__on_scroll)
        self.connect("size-allocate", self.__on_size)
        self.connect("unmap", lambda x: self.__rest())
        self.connect("focus-out-event", lambda *x: self.queue_draw())
        covers.connect("loaded", self.__on_loaded)

    def fill(self, keys):
        """
            Which covers may hang there
            @param keys as [str] => the ones to be seen first at the front
        """
        self.__keys = keys
        self.__small = {k: self.__small[k] for k in keys if k in self.__small}
        self.__signs = [None] * BANDS
        self.__lay()

    def rise(self):
        """
            Come up from below, one column a little after the other
        """
        self.__shown = list(self.gains)
        self.__turn = None
        self.__waits = self.__drawn[0] is None
        self.__risen = now() if self.__moves and not self.__waits else 0
        self.__tick()

    def turn_to(self, gains):
        """
            Go over to other loudnesses
            @param gains as [float]
        """
        self.__pull = None
        self.gains = list(gains)
        if self.__moves and self.get_mapped():
            self.__turn = (now(), list(self.__shown))
            self.__tick()
        else:
            self.__shown = list(gains)
            self.on_step(self.gains)
            self.queue_draw()

    @property
    def held(self):
        """
            The column under the hand
            @return int/None
        """
        return self.__held

    @property
    def is_still(self):
        """
            True if nothing moves by itself
            @return bool
        """
        return self.__ticking is None

    def box_of(self, band):
        """
            Where a column stands
            @param band as int
            @return (float, float, float, float) => x, y, width, height
        """
        (left, base, side) = self.__room
        high = self.__height(band)
        return (left + band * (side + GAP), base - high, side, high)

    def take_key(self, key, is_alone=False):
        """
            Arrows choose a column and pull it
            @param key as int
            @param is_alone as bool
            @return bool => True if it was for the columns
        """
        (along, by) = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0),
                       Gdk.KEY_Up: (0, 1), Gdk.KEY_Down: (0, -1)}.get(
                           key, (0, 0))
        if not (along or by) or not self.has_focus():
            return False
        if self.__held is None:
            self.__hold(0 if along >= 0 else BANDS - 1)
        elif along:
            self.__hold(max(0, min(BANDS - 1, self.__held + along)))
        if by:
            self.__change(wall_bands.bend(self.gains, self.__held, by,
                                          is_alone))
        return True

#######################
# PRIVATE             #
#######################
    @property
    def __moves(self):
        return Gtk.Settings.get_default().get_property(
            "gtk-enable-animations")

    def __hold(self, band):
        """
            Point at a column
            @param band as int/None
        """
        if band == self.__held:
            return
        self.__held = band
        self.get_accessible().set_name(
            "Equalizer" if band is None else "Equalizer, %s: %s" % (
                wall_bands.pitch(band), wall_bands.spoken(self.gains[band])))
        self.queue_draw()

    def __change(self, gains):
        """
            By hand: at once
            @param gains as [float]
        """
        self.__turn = None
        self.gains = gains
        self.__shown = list(gains)
        self.on_step(gains)
        self.queue_draw()
        self.emit("pulled")

    def __height(self, band):
        """
            How much of a column stands there now
            @param band as int
            @return float => px
        """
        side = self.__room[2]
        high = (side + GAP) * wall_bands.in_covers(self.__shown[band]) - GAP
        if self.__risen:
            high *= ease((now() - self.__risen - band * AFTER_MS) / RISE_MS)
        return max(0, high)

    def __tick(self):
        if self.__ticking is None and self.get_mapped():
            self.__ticking = self.add_tick_callback(self.__on_tick)
        self.queue_draw()

    def __on_tick(self, *ignore):
        """
            One step of a movement
            @return bool
        """
        at = now()
        if self.__risen and at - self.__risen > RISE_MS + BANDS * AFTER_MS:
            self.__risen = 0
        if self.__turn is not None:
            (began, start) = self.__turn
            far = ease((at - began) / TURN_MS)
            self.__shown = [a + (b - a) * far
                            for (a, b) in zip(start, self.gains)]
            if far >= 1:
                self.__turn = None
                self.__shown = list(self.gains)
            self.on_step(self.__shown)
        self.queue_draw()
        if self.__risen or self.__turn is not None:
            return True
        self.__ticking = None
        return False

    def __rest(self):
        """
            Nobody sees it any more
        """
        if self.__ticking is not None:
            self.remove_tick_callback(self.__ticking)
            self.__ticking = None
        if self.__turn is not None:
            self.__shown = list(self.gains)
            self.on_step(self.gains)
        (self.__turn, self.__risen, self.__pull) = (None, 0, None)
        # The columns are drawn again in a moment when they are wanted
        self.__drawn = [None] * BANDS
        self.__signs = [None] * BANDS

    def __on_size(self, widget, allocation):
        """
            Squares, as large as the window has room for, in its middle
            @param widget as Gtk.Widget
            @param allocation as Gdk.Rectangle
        """
        (w, h) = (allocation.width, allocation.height)
        side = max(8, int(min(
            (w - 2 * SIDE - (BANDS - 1) * GAP) / BANDS,
            (h - LOW - ABOVE - (HIGH - 1) * GAP) / HIGH)))
        left = (w - BANDS * side - (BANDS - 1) * GAP) // 2
        room = (left, h - LOW, side)
        if room != self.__room:
            is_new = self.__room is None or side != self.__room[2]
            self.__room = room
            if is_new:
                self.__signs = [None] * BANDS
                self.__small.clear()
                self.__lay_soon()

    def __on_loaded(self, covers, key):
        if self.get_mapped() and key in self.__keys:
            # At once: the wall may have to let go of it again
            self.__small.pop(key, None)
            self.__take(key)
            self.__lay_soon()

    def __take(self, key):
        """
            A cover as small as it hangs here
            @param key as str
            @return Cover/None => None: it is asked for
        """
        if key not in self.__small:
            cover = self.__covers.get(key)
            if cover is None or self.__room is None or\
                    self.get_window() is None:
                return None
            side = self.__room[2]
            surface = self.get_window().create_similar_surface(
                cairo.CONTENT_COLOR, side, side)
            cr = cairo.Context(surface)
            cr.scale(side / cover.size, side / cover.size)
            cr.set_source_surface(cover.surface, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_GOOD)
            cr.paint()
            self.__small[key] = Cover(surface, side, None, 0, cover.color)
        return self.__small[key]

    def __lay_soon(self):
        if self.__laying is None:
            self.__laying = GLib.timeout_add(60, self.__lay)

    def __lay(self):
        """
            Hang the covers in the columns, those that aren't there yet
            @return bool
        """
        if self.__laying is not None:
            GLib.source_remove(self.__laying)
            self.__laying = None
        if self.__room is None or self.get_window() is None:
            return False
        there = [k for k in self.__keys if not self.__covers.is_missing(k)]
        there = there[:BANDS * HIGH]
        plan = wall_bands.places(len(there))
        ready = {}
        for number in sorted({i for c in plan for i in c if i is not None},
                             reverse=True):
            ready[number] = self.__take(there[number])
        colors = [ready[i].color for i in sorted(ready)
                  if ready[i] is not None] if there else\
            [g[2][0] for g in GROUNDS if len(g[2]) > 1]
        for (band, places) in enumerate(plan):
            hung = [None if i is None else ready[i] for i in places]
            sign = tuple(id(c.surface) if c is not None else
                         (i, len(colors)) for (i, c) in zip(places, hung))
            if sign != self.__signs[band]:
                self.__signs[band] = sign
                self.__drawn[band] = self.__make(band, places, hung, colors)
        if self.__waits:
            self.rise()
        self.queue_draw()
        return False

    def __make(self, band, places, hung, colors):
        """
            Draw a whole column, nine covers high, once: moving it is then
            only showing more or less of it
            @param band as int
            @param places as (int/None)
            @param hung as [Cover/None]
            @param colors as [str]
            @return cairo.Surface
        """
        side = self.__room[2]
        surface = self.get_window().create_similar_surface(
            cairo.CONTENT_COLOR_ALPHA, side, HIGH * (side + GAP) - GAP)
        cr = cairo.Context(surface)
        for (row, (number, cover)) in enumerate(zip(places, hung)):
            y = (HIGH - 1 - row) * (side + GAP)
            alpha = 1 if row >= EVEN else QUIET
            cr.save()
            cr.rectangle(0, y, side, side)
            cr.clip()
            if cover is not None:
                cr.translate(0, y)
                cr.scale(side / cover.size, side / cover.size)
                cr.set_source_surface(cover.surface, 0, 0)
                cr.get_source().set_filter(cairo.FILTER_GOOD)
                cr.paint_with_alpha(alpha)
            elif number is not None or not colors:
                # Its cover is still on the way
                cr.set_source_rgba(*rgb("#1d2025"), 1)
                cr.paint()
            else:
                # A plain tile, in the colours of the covers there are
                light = (0.2, 0.26, 0.33, 0.4)[(band * 5 + row * 3) % 4]
                color = colors[wall_bands.strewn(band, row, len(colors))]
                cr.set_source_rgba(*tone(color, light, 0.5), alpha)
                cr.paint()
            cr.restore()
        return surface

    def __on_draw(self, widget, cr):
        """
            Draw the columns
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        if self.__room is None:
            return
        (left, base, side) = self.__room
        whole = HIGH * (side + GAP) - GAP
        for band in range(BANDS):
            (x, y, w, high) = self.box_of(band)
            if high <= 0 or self.__drawn[band] is None:
                continue
            cr.save()
            cr.rectangle(x, y, w, high)
            cr.clip()
            cr.set_source_surface(self.__drawn[band], x, base - whole)
            cr.paint_with_alpha(1 if self.is_on else 0.35)
            if band == self.__held:
                cr.set_source_rgba(1, 1, 1, 0.1)
                cr.paint()
            cr.restore()
        self.__draw_words(cr)

    def __draw_words(self, cr):
        """
            The even line, what stands at the left and right, and what the
            hand holds
            @param cr as cairo.Context
        """
        (left, base, side) = self.__room
        right = left + BANDS * (side + GAP) - GAP
        even = base - EVEN * (side + GAP) + GAP / 2
        cr.set_source_rgba(1, 1, 1, 0.75 if self.is_on else 0.3)
        cr.rectangle(left, round(even), right - left, 1)
        cr.fill()
        # Its name stands where nothing rises above it
        free = [b for b in range(1, BANDS - 1)
                if max(self.__shown[b - 1:b + 2]) < 0.4 and
                (self.__held is None or abs(b - self.__held) > 2)]
        if free and not self.__risen:
            text = "as it was made"
            (x, y, w, h) = self.box_of(free[len(free) // 2])
            length = wide(self, text, 12)
            write(self, cr, text, x + w / 2 - length / 2, even - 21,
                  length + 2, 12, "#cfd3d9", alpha=1 if self.is_on else 0.5)
        at = None
        if self.__held is not None:
            (x, y, w, h) = self.box_of(self.__held)
            middle = x + w / 2
            for (text, top, size) in (
                    (wall_bands.spoken(self.gains[self.__held]), y - 24, 14),
                    (wall_bands.pitch(self.__held), base + 8, 13)):
                length = wide(self, text, size)
                write(self, cr, text, middle - length / 2, top, length + 2,
                      size, "#ffffff")
            at = middle
            if self.has_focus() and self.get_toplevel().get_style_context()\
                    .has_class("keys"):
                cr.rectangle(x - 1, y - 1, w + 2, h + 2)
                cr.set_line_width(2)
                cr.set_source_rgb(*rgb("#ffffff"))
                cr.stroke()
        for (name, band) in NAMES:
            x = left + band * (side + GAP)
            length = wide(self, name, 12)
            if at is not None and x - 40 < at < x + length + 46:
                continue
            cr.set_source_rgb(*rgb("#3a3f47"))
            cr.rectangle(x, base + 6, 1, 22)
            cr.fill()
            write(self, cr, name, x + 7, base + 10, length + 2, 12,
                  "#9298a2")

    def __band_at(self, x):
        """
            Which column is meant: all above and below it belongs to it
            @param x as float
            @return int/None
        """
        if self.__room is None:
            return None
        (left, base, side) = self.__room
        band = int((x - left + GAP / 2) // (side + GAP))
        return band if 0 <= band < BANDS else None

    def __on_press(self, widget, event):
        band = self.__band_at(event.x)
        if event.button != 1 or band is None:
            return False
        self.grab_focus()
        if event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
            # Back to how it was made, and the neighbours a part of the way
            self.__pull = None
            self.turn_to(wall_bands.settled(wall_bands.bend(
                self.gains, band, -self.gains[band],
                event.state & Gdk.ModifierType.SHIFT_MASK)))
            self.emit("pulled")
        elif event.type == Gdk.EventType.BUTTON_PRESS:
            self.__shown = list(self.gains)
            self.__turn = None
            self.__hold(band)
            self.__pull = (band, event.y, list(self.gains))
        return True

    def __on_motion(self, widget, event):
        if self.__pull is None:
            band = self.__band_at(event.x)
            self.__hold(band)
            self.get_window().set_cursor(Gdk.Cursor.new_from_name(
                self.get_display(), "ns-resize" if band is not None else
                "default"))
            return False
        (band, y, gains) = self.__pull
        by = (y - event.y) / (self.__room[2] + GAP) * EACH
        self.__change(wall_bands.bend(
            gains, band, by, event.state & Gdk.ModifierType.SHIFT_MASK))
        return True

    def __on_release(self, widget, event):
        if event.button != 1 or self.__pull is None:
            return False
        moved = self.__pull[2] != self.gains
        self.__pull = None
        if moved:
            self.__change(wall_bands.settled(self.gains))
        return True

    def __on_leave(self, widget, event):
        if self.__pull is None and not self.has_focus():
            self.__hold(None)

    def __on_scroll(self, widget, event):
        (x, y, by_fingers) = wheel(event)
        band = self.__band_at(event.x)
        if band is None or not y:
            return False
        self.__hold(band)
        self.__change(wall_bands.bend(
            self.gains, band, -y * (0.3 if by_fingers else 1),
            event.state & Gdk.ModifierType.SHIFT_MASK))
        return True


class Columns(Gtk.Overlay):
    """
        The page: the columns, and above them the switch and the ready ones
    """

    def __init__(self, covers, tiles):
        """
            Init page
            @param covers as Covers
            @param tiles as callable => [Tile]: whose covers may hang there
        """
        Gtk.Overlay.__init__(self)
        self.__tiles = tiles
        self.__saving = None
        self.__telling = False
        self.stand = Stand(covers)
        self.stand.on_step = self.__sound
        self.stand.connect("pulled", self.__on_pulled)
        self.add(self.stand)
        row = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 0)
        row.set_valign(Gtk.Align.START)
        row.set_margin_top(20)
        # Beside the way back, which lies at the left
        row.set_margin_start(136)
        row.set_margin_end(SIDE)
        title = Gtk.Label(label="Equalizer")
        title.get_style_context().add_class("title1")
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER, margin_start=22,
                                 margin_end=30)
        self.switch.get_accessible().set_name("Equalizer")
        self.switch.connect("notify::active", self.__on_switch)
        row.add(title)
        row.add(self.switch)
        # More of them than fit: the wheel goes along, and the one that is
        # cut off at the edge says so
        self.ready = {}
        box = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 0)
        box.get_style_context().add_class("choice")
        for name in [FLAT, OWN] + [n for n in PRESETS if n != FLAT]:
            button = Gtk.ToggleButton(label=name)
            button.connect("clicked", self.__on_ready, name)
            self.ready[name] = button
            box.add(button)
        self.ready[OWN].set_no_show_all(True)
        self.__along = Gtk.ScrolledWindow()
        self.__along.set_policy(Gtk.PolicyType.EXTERNAL,
                                Gtk.PolicyType.NEVER)
        self.__along.get_style_context().add_class("along")
        self.__along.add(box)
        self.__along.connect("scroll-event", self.__on_along)
        row.pack_start(self.__along, True, True, 0)
        self.add_overlay(row)
        self.connect("unmap", lambda x: self.save())
        self.show_all()

    def show_now(self):
        """
            As it is in the settings, with the covers there are now
        """
        settings = App().settings
        self.stand.gains = wall_bands.whole(settings.get_value("equalizer"))
        self.stand.fill(list(dict.fromkeys(
            t.key for t in self.__tiles()))[:CANDIDATES])
        self.__tell()
        self.stand.rise()
        GLib.idle_add(self.__show_ready)

    def save(self):
        """
            Keep it for the next time
        """
        if self.__saving is None:
            return False
        GLib.source_remove(self.__saving)
        self.__saving = None
        gains = GLib.Variant("ad", self.stand.gains)
        App().settings.set_value("equalizer", gains)
        if wall_bands.name_of(self.stand.gains) == OWN:
            App().settings.set_value("equalizer-custom", gains)
        return False

#######################
# PRIVATE             #
#######################
    def __own(self):
        """
            What somebody pulled into shape last
            @return [float]/None
        """
        gains = wall_bands.whole(App().settings.get_value(
            "equalizer-custom"))
        return gains if wall_bands.name_of(gains) == OWN else None

    def __tell(self):
        """
            Light what is on
        """
        self.__telling = True
        is_on = bool(App().settings.get_value("equalizer-enabled"))
        self.switch.set_active(is_on)
        self.stand.is_on = is_on
        name = wall_bands.name_of(self.stand.gains)
        self.ready[OWN].set_visible(name == OWN or self.__own() is not None)
        for (n, button) in self.ready.items():
            button.set_active(n == name)
        self.stand.queue_draw()
        self.__telling = False

    def __show_ready(self):
        """
            The row begins at its left, unless the one that is on would then
            be out of sight
            @return bool
        """
        box = self.ready[wall_bands.name_of(self.stand.gains)]\
            .get_allocation()
        along = self.__along.get_hadjustment()
        along.set_value(0)
        along.clamp_page(box.x - 50, box.x + box.width + 50)
        return False

    def __sound(self, gains):
        """
            The music goes along at once
            @param gains as [float]
        """
        for plugin in App().player.plugins:
            plugin.set_gains(gains)

    def __save_soon(self):
        if self.__saving is not None:
            GLib.source_remove(self.__saving)
        self.__saving = GLib.timeout_add(SAVE_MS, self.save)

    def __on_pulled(self, stand):
        self.__save_soon()
        if not App().settings.get_value("equalizer-enabled"):
            # Whoever pulls wants to hear it
            self.switch.set_active(True)
        self.__tell()

    def __on_switch(self, switch, *ignore):
        if self.__telling:
            return
        # The new filter reads the loudnesses from there
        self.save()
        App().settings.set_value("equalizer-enabled",
                                 GLib.Variant("b", switch.get_active()))
        try:
            for plugin in App().player.plugins:
                plugin.build_audiofilter()
            App().player.reload_track()
        except Exception as e:
            Logger.error("Columns::__on_switch(): %s", e)
        self.__tell()

    def __on_ready(self, button, name):
        if self.__telling:
            return
        gains = self.__own() if name == OWN else\
            wall_bands.whole(PRESETS[name])
        if gains is not None:
            self.stand.turn_to(gains)
            self.__on_pulled(self.stand)
        self.__tell()

    def __on_along(self, widget, event):
        (x, y, by_fingers) = wheel(event)
        along = self.__along.get_hadjustment()
        along.set_value(along.get_value() +
                        (x or y) * (14 if by_fingers else 90))
        return True


def said(gains, is_on):
    """
        How it stands, in a word or two
        @param gains as [float]
        @param is_on as bool
        @return str
    """
    return wall_bands.name_of(wall_bands.whole(gains)) + "." if is_on else\
        "Off."

