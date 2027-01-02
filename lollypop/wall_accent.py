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

from colorsys import hls_to_rgb, rgb_to_hls
from functools import lru_cache
from zlib import crc32

"""
    The colour a desktop marks things with. The window's edge always has it;
    whoever chooses it in the preferences also gets it where a cover is
    missing and on what is chosen. Otherwise those are grey and white, as
    they were.
    The desktop itself is asked first (KDE from 5.27, GNOME from 47 and
    Cinnamon answer), then the GTK theme; both say so when it changes.
    Nobody waits for an answer. Another system asks in its own way: Desktop
    is the only part that knows how.
    The sums at the top know no window: they can be tried by themselves.
"""

OFTEN = 100            # ms from one new colour to the next that is told

GROUND = "#0d0e10"     # the window's own dark, as wall_theme has it
WHITE = "#eef0f3"      # what is chosen, for whoever didn't choose a colour
ON_WHITE = "#111316"   # and what stands on it
LIGHT = "#ffffff"      # an icon on a marked button is light, or dark
NAME = "#eef0f3"       # what is written on a tile: the name
MAKER = "#d3dbe2"      # and who made it
READS = 4.5            # to 1: writing, and an icon on a button
SEEN = 3               # to 1: a button on the ground that lies there
PLAYED = 0.44          # how light the played part of the line is, at most
ON_LINE = "#f1f3f5"    # the smaller of the two writings on it


def rgb(color):
    """
        "#rrggbb" as three numbers from 0 to 1
        @param color as str
        @return (float, float, float)
    """
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def named(values):
    """
        Three numbers from 0 to 1 as "#rrggbb"
        @param values as (float, float, float)
        @return str
    """
    return "#%02x%02x%02x" % tuple(
        round(min(1, max(0, v)) * 255) for v in values)


def brightness(color):
    """
        How bright the eye takes a colour to be, from 0 to 1
        @param color as str
        @return float
    """
    return sum(share * (v / 12.92 if v <= 0.04045 else
                        ((v + 0.055) / 1.055) ** 2.4)
               for (share, v) in zip((0.2126, 0.7152, 0.0722), rgb(color)))


def contrast(one, other):
    """
        How well one colour is told from another: 1 not at all, 21 black
        from white. Writing wants 4.5, a button 3
        @param one as str
        @param other as str
        @return float
    """
    (a, b) = sorted((brightness(one), brightness(other)))
    return (b + 0.05) / (a + 0.05)


@lru_cache(maxsize=512)
def halves(color, lit=0):
    """
        The song that plays, on the line: what has played, and the rest.
        What has played is light, and darker only where white writing would
        drown in it (yellow, green); the rest goes along, so that one still
        tells them apart
        @param color as str => its cover's
        @param lit as float => so much lighter is the rest, under the mouse
        @return ((float, float, float), (float, float, float))
    """
    (hue, ignore, strength) = rgb_to_hls(*rgb(color))
    light = PLAYED
    while contrast(named(hls_to_rgb(hue, light, min(strength, 0.4))),
                   ON_LINE) < READS:
        light -= 0.005
    return (hls_to_rgb(hue, light, min(strength, 0.4)),
            hls_to_rgb(hue, 0.27 - (PLAYED - light) * 0.4 + lit,
                       min(strength, 0.36)))


def marked(accent, ground=GROUND, least=SEEN):
    """
        What is chosen, in the accent. One that is too dark to be seen on
        the ground is made lighter, its hue kept; the icon on it is dark or
        light, whichever reads better
        @param accent as str
        @param ground as str => the lightest that lies behind it
        @param least as float => how well it has to be seen there
        @return (str, str) => the button, what stands on it
    """
    (hue, light, strength) = rgb_to_hls(*rgb(accent))
    while True:
        color = named(hls_to_rgb(hue, light, strength))
        on = max((ON_WHITE, LIGHT), key=lambda c: contrast(color, c))
        if light >= 1 or (contrast(color, ground) >= least and
                          contrast(color, on) >= READS):
            return (color, on)
        light = min(1, light + 0.01)


def warmth(hue):
    """
        How near a hue is to amber. In the dark these turn olive and brown,
        and the eye has another name for every few degrees of them
        @param hue as float => from 0 to 1
        @return float => 1 at amber, 0 from 45 degrees beside it on
    """
    return max(0, 1 - abs((hue * 360 + 140) % 360 - 180) / 45)


def left_by(accent, name):
    """
        The colour a record without a cover leaves behind, as a cover leaves
        its own: the accent's, its hue a little different for each name.
        From the name's letters: the same at every start
        @param accent as str
        @param name as str/None => None: the accent's own hue
        @return str
    """
    values = rgb(accent)
    (hue, light, strength) = rgb_to_hls(*values)
    # Nearly black or nearly white has no colour, whatever the sums say
    strength = min(strength, 2.5 * (max(values) - min(values)))
    # Up to 18 degrees either way, near amber only 8: all of them stay in the
    # accent's family, and orange doesn't turn olive
    turn = 0 if name is None else (18 - 10 * warmth(hue)) *\
        (crc32(name.encode("utf-8")) % 61 - 30) / 30 / 360
    return named(hls_to_rgb((hue + turn) % 1, 0.5, strength))


def shade(color, name, light, most, writing=()):
    """
        A dark shade of such a colour to stand something on, a little
        lighter or darker for each name, and dark enough for what is
        written on it
        @param color as str => see left_by()
        @param name as str
        @param light as float
        @param most as float => how much colour at most
        @param writing as (str) => the colours of what is written on it
        @return (float, float, float)
    """
    (hue, ignore, strength) = rgb_to_hls(*rgb(color))
    light += ((crc32((name or "").encode("utf-8")) >> 8) % 9 - 4) / 100
    # A warm colour wants more of itself in the dark, or it is only brown
    warm = warmth(hue)
    (light, most) = (light + 0.03 * warm, min(1, most * (1 + 0.6 * warm)))
    while True:
        found = named(hls_to_rgb(hue, max(0, light), min(strength, most)))
        if light <= 0 or all(contrast(found, ink) >= READS
                             for ink in writing):
            # As the screen shows it: what was measured is what is seen
            return rgb(found)
        light -= 0.01


def said(value):
    """
        What the desktop answered, as a colour
        @param value as GLib.Variant => (ddd), wrapped once or twice
        @return str/None => None: it has none
    """
    while value is not None and value.get_type_string() == "v":
        value = value.get_variant()
    if value is None or value.get_type_string() != "(ddd)":
        return None
    values = value.unpack()
    # Outside of 0 to 1 means "none": GNOME says so where nothing is set
    if not all(0 <= v <= 1 for v in values):
        return None
    return named(values)


class Desktop:
    """
        Asks the desktop for its colour over the message bus, and hears when
        it is another. No bus, nobody there, no answer, somebody who comes
        later or goes: all the same, there is none until it says one
    """
    NAME = "org.freedesktop.portal.Desktop"
    PATH = "/org/freedesktop/portal/desktop"
    SETTINGS = "org.freedesktop.portal.Settings"
    WHAT = ("org.freedesktop.appearance", "accent-color")
    LIMIT = 20000    # ms an answer may take. Nothing stands still meanwhile

    def __init__(self, heard):
        """
            Init desktop
            @param heard as callable => (str/None): its colour, or none
        """
        self.__heard = heard
        self.__bus = None
        self.__asked = 0

    def start(self, bus):
        """
            Begin to listen
            @param bus as Gio.DBusConnection/None => None: there is no bus
        """
        if bus is None or self.__bus is not None:
            return
        self.__bus = bus
        bus.signal_subscribe(
            self.NAME, self.SETTINGS, "SettingChanged", self.PATH,
            self.WHAT[0], Gio.DBusSignalFlags.NONE, self.__on_changed)
        # It is started if it sleeps, as every program does that asks it
        Gio.bus_watch_name_on_connection(
            bus, self.NAME, Gio.BusNameWatcherFlags.AUTO_START,
            lambda *ignore: self.__ask("ReadOne"),
            lambda *ignore: self.__hear(None))

    def __ask(self, how):
        """
            Ask, and go on with everything else
            @param how as str => "ReadOne", or "Read" as older ones have it
        """
        self.__asked += 1
        self.__bus.call(
            self.NAME, self.PATH, self.SETTINGS, how,
            GLib.Variant("(ss)", self.WHAT), GLib.VariantType.new("(v)"),
            Gio.DBusCallFlags.NONE, self.LIMIT, None, self.__on_answer,
            (how, self.__asked))

    def __on_answer(self, bus, result, asked):
        (how, number) = asked
        try:
            answer = bus.call_finish(result)
        except GLib.Error as e:
            if how == "ReadOne" and "UnknownMethod" in (e.message or ""):
                self.__ask("Read")
            # Anything else: it doesn't know the colour, or was too slow
            return
        if number == self.__asked:
            self.__hear(said(answer.get_child_value(0)))

    def __on_changed(self, bus, sender, path, interface, signal, words):
        if words.n_children() == 3 and\
                words.get_child_value(1).get_type_string() == "s" and\
                words.get_child_value(1).get_string() == self.WHAT[1]:
            self.__hear(said(words.get_child_value(2)))

    def __hear(self, color):
        # Whatever was asked before is older than this
        self.__asked += 1
        self.__heard(color)


class Accent(GObject.Object):
    """
        The colour as it is now, for everything that is painted with it
    """
    __gsignals__ = {
        # Another colour, or another choice: what shows it is painted again
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        """
            Init accent
        """
        GObject.Object.__init__(self)
        self.__desktop = None
        self.__theme = None
        self.__chosen = False
        self.__ground = GROUND
        self.__widget = None
        # A colour was told a moment ago, and another came since
        self.__rests = None
        self.__waits = False
        self.__asks = Desktop(self.__on_desktop)

    def start(self, widget, bus):
        """
            Begin with the theme's colour, and ask the desktop for its own
            @param widget as Gtk.Widget => the window: its theme counts
            @param bus as Gio.DBusConnection/None
        """
        self.__widget = widget
        # Its style changes with the theme's colour: see wall_theme's CSS
        widget.connect("style-updated", lambda x: self.__look())
        self.__look()
        self.__asks.start(bus)

    def choose(self, yes):
        """
            With the colour where a cover is missing and on what is chosen,
            or grey and white
            @param yes as bool
        """
        if yes != self.__chosen:
            self.__chosen = yes
            self.emit("changed")

    def stand_on(self, ground):
        """
            What is chosen has to be seen on this
            @param ground as str => the lightest that lies behind it
        """
        was = self.marked
        self.__ground = ground
        if self.marked != was:
            self.emit("changed")

    @property
    def is_chosen(self):
        """
            True if somebody wants the colour, and there is one
            @return bool
        """
        return self.__chosen and self.color is not None

    @property
    def color(self):
        """
            The desktop's colour, or else the theme's
            @return str/None
        """
        return self.__desktop or self.__theme

    @property
    def of_desktop(self):
        """
            Only what the desktop itself said
            @return str/None
        """
        return self.__desktop

    @property
    def marked(self):
        """
            What is chosen, and what stands on it
            @return (str, str)
        """
        return marked(self.color, self.__ground) if self.is_chosen\
            else (WHITE, ON_WHITE)

    @property
    def thin(self):
        """
            The same for a thin sign, the closing cross: it has to be found
            as easily as writing
            @return str
        """
        return marked(self.color, self.__ground, READS)[0]

    def left_by(self, name, grey):
        """
            The colour a record without a cover leaves behind
            @param name as str => the record's
            @param grey as str => what it is for whoever didn't choose
            @return str
        """
        return left_by(self.color, name) if self.is_chosen else grey

    def tile(self, name, grey):
        """
            What stands where a record has no cover, with its name on it
            @param name as str => the record's
            @param grey as str => what it is for whoever didn't choose
            @return (float, float, float)
        """
        return self.shade(name, 0.27, 0.5, grey)

    def shade(self, name, light, most, grey, writing=(NAME, MAKER)):
        """
            What stands where a record has no cover
            @param name as str => the record's
            @param light as float
            @param most as float
            @param grey as str => what it is for whoever didn't choose
            @param writing as (str)
            @return (float, float, float)
        """
        if not self.is_chosen:
            return rgb(grey)
        return shade(left_by(self.color, name), name, light, most, writing)

    def __look(self):
        """
            What the theme says now
        """
        (found, color) = self.__widget.get_style_context().lookup_color(
            "theme_selected_bg_color")
        theme = named((color.red, color.green, color.blue)) if found\
            else None
        if theme != self.__theme:
            was = self.color
            self.__theme = theme
            if self.color != was:
                self.__tell()

    def __on_desktop(self, color):
        if color != self.__desktop:
            self.__desktop = color
            self.__tell()

    def __tell(self):
        """
            Another colour: say so at once, and then rest a moment. A
            wallpaper that fades says a hundred of them, and only the newest
            is worth painting
        """
        if self.__rests is None:
            self.__rests = GLib.timeout_add(OFTEN, self.__on_rested)
            self.emit("changed")
        else:
            self.__waits = True

    def __on_rested(self):
        self.__rests = None
        if self.__waits:
            self.__waits = False
            self.__tell()
        return False


# The one there is
accent = Accent()
