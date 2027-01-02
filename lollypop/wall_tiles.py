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

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from colorsys import hls_to_rgb, rgb_to_hls

from lollypop.wall_accent import accent, left_by, named, rgb
from lollypop.wall_theme import TEXT, TEXT2, icon

"""
    What the preferences are made of: choices as small grey windows whose
    broad side is the line, as on the phone; the names of the parts at the
    left; and one sentence under each group, about the choice that counts or
    the one that is pointed at.
    Drawn first in design/mockups/preferences-2026-12-28/proposal.html
"""

STEPS = {Gdk.KEY_Left: -1, Gdk.KEY_Up: -1, Gdk.KEY_KP_Left: -1,
         Gdk.KEY_KP_Up: -1, Gdk.KEY_Right: 1, Gdk.KEY_Down: 1,
         Gdk.KEY_KP_Right: 1, Gdk.KEY_KP_Down: 1}

# A drawing lies on a ground of 112 by 70. F is its colour, B the same at
# half strength, M what matters most in it, H and K the ground showing
# through, L a line that matters
INKS = {"F": 'fill="INK"', "B": 'fill="INK" opacity=".5"', "M":
        'fill="STRONG"', "H": 'fill="GROUND"', "K": 'fill="GROUND"',
        "L": 'fill="none" stroke="STRONG" stroke-width="2.4" '
             'stroke-linecap="round" stroke-linejoin="round"'}
# Not chosen, pointed at, chosen: ground, drawing, what matters most. The
# grounds are those of .picture in wall_theme.py
COLORS = {"rest": ("#202329", "#a9aeb7", "#ffffff"),
          "near": ("#2a2e36", "#c9cdd4", "#ffffff"),
          "on": ("#eef0f3", "#111316", "#111316")}


def colors(state):
    """
        The colours of a drawing. What is chosen is white, or has the
        desktop's colour for whoever chose that. A tile in the drawing can
        show the desktop's colour as it is now, whatever is chosen
        @param state as str => see COLORS
        @return (str, str, str, str, str) => ground, drawing, what matters
                most, such a tile, what is written on it
    """
    if state == "on":
        (mark, on) = accent.marked
        return (mark, on, on, on, mark)
    tile = "#5a6472"
    if accent.color is not None:
        (hue, light, strength) = rgb_to_hls(*rgb(left_by(accent.color, None)))
        # Lighter than on the wall: the drawing is small, its ground grey
        tile = named(hls_to_rgb(hue, 0.38, min(strength, 0.6)))
    return COLORS[state] + (tile, "#ffffff")


def box(ink, x, y, wide, high, round_=2):
    return '<rect %s x="%s" y="%s" width="%s" height="%s" rx="%s"/>' % (
        ink, x, y, wide, high, round_)


def along(y, high, parts, x, ink="B"):
    """
        Songs beside each other
        @return str
    """
    said = ""
    for wide in parts:
        said += box(ink, x, y, wide, high)
        x += wide + 2
    return said


def down(x, wide, parts, y):
    """
        Songs under each other
        @return str
    """
    said = ""
    for high in parts:
        said += box("B", x, y, wide, high)
        y += high + 2
    return said


def covers(across, left, top, last=9):
    """
        A wall of three rows
        @param across as int => covers in a row
        @param left as int
        @param top as int
        @param last as int => and how many are left of the last one
        @return str
    """
    return "".join(box("B", left + i * 21, top + j * 21, 17, 17, 1.5)
                   for i in range(across) for j in range(3)
                   if j < 2 or i < last)


def dots(places):
    return "".join('<circle K cx="%s" cy="%s" r="2.5"/>' % p for p in places)


WINDOW = box("F", 0, 0, 112, 70, 9) + box("H", 5, 5, 102, 60, 5)
DRAWINGS = {
    "place-top": WINDOW + along(8, 12, (27, 18, 33, 12), 8, "F"),
    "place-right": WINDOW + "".join(box("F", 89, y, 15, high) for (y, high)
                                    in ((8, 17), (27, 11), (40, 22))),
    "mark-runs-top": along(24, 22, (34, 22, 40, 8), 2) +
    box("M", 20, 13, 3, 44, 1.5) + '<path L d="M31 13h15M41.5 8l5 5-5 5"/>',
    "mark-stays-top": along(24, 22, (20, 40, 26, 18), 2) +
    box("M", 54.5, 11, 3, 48, 1.5) + '<circle M cx="56" cy="35" r="9"/>'
    '<path K d="M53.3 30.5v9l7-4.5z"/><path L d="M98 13H83M87.5 8l-5 5 5 5"/>',
    "mark-runs-right": down(47, 20, (26, 16, 22), 2) +
    box("M", 33, 14, 48, 3, 1.5) + '<path L d="M25 20v15M20 30.5l5 5 5-5"/>',
    "mark-stays-right": down(47, 20, (14, 30, 20), 2) +
    box("M", 33, 33.5, 48, 3, 1.5) + '<circle M cx="57" cy="35" r="9"/>'
    '<path K d="M54.3 30.5v9l7-4.5z"/><path L d="M25 60V45M20 49.5l5-5 5 5"/>',
    "thin": box("F", 30, 14, 13, 42) + box("B", 48, 14, 42, 42),
    "square": box("F", 12, 14, 42, 42) + box("B", 59, 14, 42, 42),
    "art-cover": WINDOW + '<circle fill="INK" opacity=".22" cx="56" cy="35" '
    'r="25"/><circle fill="INK" opacity=".3" cx="56" cy="35" r="19"/>' +
    box("F", 44, 23, 24, 24),
    # A cover, and beside it a record that has none: only its name
    "missing-grey": box("B", 8, 13, 44, 44) +
    '<circle K cx="30" cy="35" r="12"/><circle B cx="30" cy="35" r="3.5"/>'
    '<rect fill="INK" opacity=".24" x="60" y="13" width="44" height="44" '
    'rx="2"/>' + box("F", 66, 19, 24, 4.5, 2) + box("B", 66, 27.5, 15, 3.5,
                                                   1.5),
    "missing-desktop": box("B", 8, 13, 44, 44) +
    '<circle K cx="30" cy="35" r="12"/><circle B cx="30" cy="35" r="3.5"/>'
    '<rect fill="TILE" x="60" y="13" width="44" height="44" rx="2"/>'
    '<rect fill="WORDS" x="66" y="19" width="32" height="7" rx="2"/>'
    '<rect fill="WORDS" opacity=".7" x="66" y="30" width="20" height="4.5" '
    'rx="1.5"/>',
    "art-artist": WINDOW + '<circle B cx="56" cy="27" r="11"/>'
    '<path B d="M30 65c1-14 11-21 26-21s25 7 26 21z"/>' +
    box("H", 70.5, 35.5, 25, 25, 3) + box("F", 73, 38, 20, 20, 1.5),
    # Where the tool with the size is
    "tool-right": covers(5, 4, 4, 2) +
    box("M", 46, 50, 62, 14, 7) + dots(((56, 57), (66, 57), (76, 57))) +
    box("K", 84, 56, 14, 2, 1),
    "tool-top": covers(4, 6, 6) +
    box("M", 92, 6, 14, 58, 7) + dots(((99, 16), (99, 26), (99, 36))) +
    box("K", 98, 44, 2, 13, 1)
}


def drawing(name, wide, colors, scale, window):
    """
        Draw it once and keep it
        @param name as str => in DRAWINGS
        @param wide as int => 112 by 70 is its shape
        @param colors as (str, str, str) => see COLORS, or five: see colors()
        @param scale as int
        @param window as Gdk.Window
        @return cairo.Surface
    """
    said = DRAWINGS[name]
    if '"TILE"' not in said:
        # Nothing in it has the desktop's colour
        colors = colors[:3]
    key = (name, wide, colors, scale)
    if key not in drawing.kept:
        (ground, ink, strong) = colors[:3]
        (tile, words) = colors[3:] or (ink, ground)
        for (letter, means) in INKS.items():
            for shape in ("rect", "circle", "path"):
                said = said.replace("<%s %s " % (shape, letter),
                                    "<%s %s " % (shape, means))
        for (word, color) in (("INK", ink), ("STRONG", strong),
                              ("GROUND", ground), ("TILE", tile),
                              ("WORDS", words)):
            said = said.replace('"%s"' % word, '"%s"' % color)
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" '
               'height="%d" viewBox="0 0 112 70">%s</svg>') % (
                   wide * scale, round(wide * scale * 70 / 112), said)
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.write(svg.encode("utf-8"))
        loader.close()
        drawing.kept[key] = Gdk.cairo_surface_create_from_pixbuf(
            loader.get_pixbuf(), scale, window)
    return drawing.kept[key]


drawing.kept = {}


def forget(*ignore):
    """
        Another colour: the drawings that had the one before are thrown away
    """
    plain = set(COLORS.values())
    for key in [k for k in drawing.kept if k[2] not in plain]:
        del drawing.kept[key]


accent.connect("changed", forget)


def one_of(buttons):
    """
        Buttons of which one counts. Tab stops at that one and goes on to
        something else; the arrows choose another
        @param buttons as [Gtk.RadioButton]
    """
    def on_toggled(button):
        button.set_can_focus(button.get_active())

    def on_press(button, event):
        # It takes the keyboard before it counts
        button.set_can_focus(True)
        return False

    def on_key(button, event):
        step = STEPS.get(event.keyval)
        if step is None or event.state & (Gdk.ModifierType.CONTROL_MASK |
                                          Gdk.ModifierType.MOD1_MASK):
            return False
        at = buttons.index(button) + step
        if 0 <= at < len(buttons):
            buttons[at].set_active(True)
            buttons[at].grab_focus()
        return True
    for button in buttons:
        if button is not buttons[0]:
            button.join_group(buttons[0])
        on_toggled(button)
        button.connect("toggled", on_toggled)
        button.connect("button-press-event", on_press)
        button.connect("key-press-event", on_key)


class Tile(Gtk.RadioButton):
    """
        A choice that is a picture with its name below. What is chosen turns
        round, dark on light, as the pages and the tool do it
    """

    def __init__(self, name, says, size):
        """
            Init tile
            @param name as str => in DRAWINGS
            @param says as str
            @param size as (int, int)
        """
        Gtk.RadioButton.__init__(self)
        self.set_mode(False)
        self.__name = name
        self.__size = size
        self.get_style_context().add_class("tile")
        part = Gtk.Box.new(Gtk.Orientation.VERTICAL, 8)
        self.__picture = Gtk.Image()
        self.__picture.get_style_context().add_class("picture")
        part.add(self.__picture)
        part.add(Gtk.Label(label=says))
        self.add(part)
        self.resize(size)
        self.connect("state-flags-changed", self.__update)
        self.connect("notify::scale-factor", self.__update)
        # With another colour it is drawn anew, once somebody sees it
        self.__stale = False
        told = accent.connect("changed", self.__on_accent)
        self.connect("destroy", lambda x: accent.disconnect(told))
        self.connect("map", self.__on_map)

    def resize(self, size):
        """
            As large as there is room for
            @param size as (int, int)
        """
        self.__size = size
        self.__picture.set_size_request(*size)
        self.__update()

    def set_drawing(self, name):
        """
            Show something else
            @param name as str => in DRAWINGS
        """
        self.__name = name
        self.__update()

    @property
    def drawn(self):
        """
            What it shows, for tests
            @return str
        """
        return self.__name

    def __on_accent(self, *ignore):
        self.__stale = True
        self.__on_map()

    def __on_map(self, *ignore):
        if self.__stale and self.get_mapped():
            self.__update()

    def __update(self, *ignore):
        (w, h) = self.__size
        near = self.get_state_flags() & Gtk.StateFlags.PRELIGHT
        self.__stale = False
        self.__picture.set_from_surface(drawing(
            self.__name, min(120, w, int(h * 0.86 * 112 / 70)),
            colors("on" if self.get_active() else "near" if near else "rest"),
            self.get_scale_factor(), self.get_window()))


class Chapter(Gtk.RadioButton):
    """
        A part of the preferences, by its name and what is in it
    """

    def __init__(self, name, title, under):
        """
            Init chapter
            @param name as str => its icon
            @param title as str
            @param under as str
        """
        Gtk.RadioButton.__init__(self)
        self.set_mode(False)
        self.__name = name
        self.get_style_context().add_class("chapter")
        self.get_accessible().set_name(title)
        row = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 14)
        self.__sign = Gtk.Image()
        self.__sign.get_style_context().add_class("sign")
        self.__sign.set_size_request(40, 40)
        self.__sign.set_valign(Gtk.Align.CENTER)
        row.add(self.__sign)
        words = Gtk.Box.new(Gtk.Orientation.VERTICAL, 1)
        words.set_valign(Gtk.Align.CENTER)
        head = Gtk.Label(label=title, xalign=0)
        head.get_style_context().add_class("head")
        words.add(head)
        self.__under = Gtk.Label(xalign=0)
        self.__under.get_style_context().add_class("under")
        words.add(self.__under)
        row.add(words)
        self.add(row)
        self.say(under)
        self.connect("state-flags-changed", self.__update)
        self.connect("notify::scale-factor", self.__update)
        told = accent.connect("changed", self.__update)
        self.connect("destroy", lambda x: accent.disconnect(told))
        self.__update()

    def say(self, under):
        """
            What is in it
            @param under as str
        """
        self.__under.set_text(under)
        self.get_accessible().set_description(under)

    @property
    def said(self):
        """
            For tests
            @return str
        """
        return self.__under.get_text()

    def __update(self, *ignore):
        near = self.get_state_flags() & Gtk.StateFlags.PRELIGHT
        self.__sign.set_from_surface(icon(
            self.__name, 22, accent.marked[1] if self.get_active() else
            "#ffffff" if near else TEXT2, self.get_scale_factor(),
            self.get_window()))


class Caption(Gtk.Stack):
    """
        One sentence, about the choice that counts or the one the mouse is
        on. As high as the longest of them, so that nothing jumps
    """

    def __init__(self, *groups):
        """
            Init caption
            @param groups as ([Gtk.RadioButton], [str]) => what each choice
                   does. Left alone, it speaks of the first group
        """
        Gtk.Stack.__init__(self)
        self.set_homogeneous(True)
        self.__groups = []
        for (buttons, says) in groups:
            labels = []
            for (button, text) in zip(buttons, says):
                label = Gtk.Label(label=text, xalign=0, yalign=0, wrap=True)
                label.get_style_context().add_class("about")
                label.show()
                self.add(label)
                labels.append(label)
                button.get_accessible().set_description(text)
                button.connect("state-flags-changed", self.__update)
            self.__groups.append(list(zip(buttons, labels)))
        self.__update()

    @property
    def said(self):
        """
            What it says now, for tests
            @return str
        """
        return self.get_visible_child().get_text()

    def __update(self, *ignore):
        def first(pairs, test):
            return next((label for (button, label) in pairs
                         if test(button)), None)
        everything = [pair for group in self.__groups for pair in group]
        label = first(everything, lambda b: b.get_state_flags() &
                      Gtk.StateFlags.PRELIGHT)
        if label is None and self.get_toplevel().get_style_context()\
                .has_class("keys"):
            label = first(everything, lambda b: b.has_focus())
        if label is None:
            label = first(self.__groups[0], lambda b: b.get_active())
        # None: from one choice to the next there is a moment without any
        if label is not None:
            self.set_visible_child(label)


class Column(Gtk.Box):
    """
        Things under each other: as wide as it is told, or as one part of it
        is, however long the sentences are. In less room it is narrower
    """

    def __init__(self, wide, spacing=0):
        """
            Init column
            @param wide as int/Gtk.Widget
            @param spacing as int
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL,
                         spacing=spacing)
        self.__wide = wide
        self.set_halign(Gtk.Align.START)
        self.set_valign(Gtk.Align.START)

    def do_get_preferred_width(self):
        """
            How wide it has to be, and wants to be
            @return (int, int)
        """
        least = Gtk.Box.do_get_preferred_width(self)[0]
        wide = self.__wide if isinstance(self.__wide, int) else\
            self.__wide.get_preferred_width()[1]
        return (least, max(least, wide))


class Pair(Gtk.Fixed):
    """
        Two things beside each other, or one under the other where there is
        no room for both. A Gtk.FlowBox never asks for more than one of them
        needs, and a Gtk.Box wants to lay out its own frame
    """

    def __init__(self, first, second, gap, below):
        """
            Init pair
            @param first as Gtk.Widget
            @param second as Gtk.Widget
            @param gap as int => px between them when they lie side by side
            @param below as int => and when one is under the other
        """
        Gtk.Fixed.__init__(self)
        self.__gap = gap
        self.__below = below
        for widget in (first, second):
            self.add(widget)

    def set_gap(self, gap):
        """
            Another distance between them
            @param gap as int
        """
        self.__gap = gap
        self.queue_resize()

    @property
    def is_wide(self):
        """
            True if they lie side by side
            @return bool
        """
        return len(self.__places(self.get_allocated_width())[0]) == 2

    def __places(self, wide):
        """
            Who stands where
            @param wide as int
            @return [[(Gtk.Widget, int)]] => lines, and how wide each may be
        """
        children = self.get_children()
        wants = [child.get_preferred_width()[1] for child in children]
        if sum(wants) + self.__gap <= wide:
            return [list(zip(children, wants))]
        return [[(child, min(want, wide))]
                for (child, want) in zip(children, wants)]

    def __high(self, line):
        return max(child.get_preferred_height_for_width(wide)[1]
                   for (child, wide) in line)

    def do_get_request_mode(self):
        """
            How high it is depends on how wide it is
            @return Gtk.SizeRequestMode
        """
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        """
            One of them has to fit, both would like to
            @return (int, int)
        """
        sizes = [c.get_preferred_width() for c in self.get_children()]
        return (max(size[0] for size in sizes),
                sum(size[1] for size in sizes) + self.__gap)

    def do_get_preferred_height_for_width(self, wide):
        """
            @param wide as int
            @return (int, int)
        """
        highs = [self.__high(line) for line in self.__places(wide)]
        high = sum(highs) + self.__below * (len(highs) - 1)
        return (high, high)

    def do_get_preferred_height(self):
        """
            @return (int, int)
        """
        return self.do_get_preferred_height_for_width(
            self.get_preferred_width()[1])

    def do_size_allocate(self, allocation):
        """
            Give both their place
            @param allocation as Gdk.Rectangle
        """
        self.set_allocation(allocation)
        y = allocation.y
        for line in self.__places(allocation.width):
            high = self.__high(line)
            x = allocation.x
            for (child, wide) in line:
                place = Gdk.Rectangle()
                (place.x, place.y) = (x, y)
                (place.width, place.height) = (wide, high)
                child.size_allocate(place)
                x += wide + self.__gap
            y += high + self.__below


class Row(Gtk.Box):
    """
        Something to change: its name, a word about it, and what changes it
    """

    def __init__(self, title, about="", control=None, called=None):
        """
            Init row
            @param title as str => "": what it says needs no name
            @param about as str/Gtk.Widget
            @param control as Gtk.Widget
            @param called as str => what the control is called for somebody
                   who only hears it. None: like the row
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.HORIZONTAL,
                         spacing=28)
        self.get_style_context().add_class("row")
        words = Gtk.Box.new(Gtk.Orientation.VERTICAL, 3)
        words.set_valign(Gtk.Align.CENTER)
        self.title = Gtk.Label(label=title, xalign=0, wrap=True)
        self.title.get_style_context().add_class("setting")
        self.title.set_no_show_all(not title)
        words.add(self.title)
        if isinstance(about, str):
            self.about = Gtk.Label(label=about, xalign=0, wrap=True,
                                   max_width_chars=66)
            self.about.get_style_context().add_class("about")
            self.about.set_no_show_all(not about)
        else:
            self.about = about
        words.add(self.about)
        self.pack_start(words, True, True, 0)
        if control is not None:
            control.set_valign(Gtk.Align.CENTER)
            if called or title:
                # Without either the control says itself what it is, as a
                # button does with the words on it. An empty name would
                # count as its name, and a screen reader had nothing to read
                control.get_accessible().set_name(called or title)
            self.pack_end(control, False, False, 0)

    def tell(self, *parts):
        """
            What the app reports stands in light, what explains in grey
            @param parts as (str, bool) => a sentence, True if it is light
        """
        self.about.set_markup(" ".join(
            '<span color="%s">%s</span>' % (
                TEXT if light else TEXT2, GLib.markup_escape_text(text))
            for (text, light) in parts if text))
        self.about.show()
