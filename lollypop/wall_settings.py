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
from gi.repository import (
    Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Handy, Pango)

from os import path
from threading import Thread
from urllib.parse import unquote

from lollypop.define import App, ScanType
from lollypop.logger import Logger
from lollypop.sqlcursor import SqlCursor
from lollypop.wall_columns import said
from lollypop.wall_canvas import THIN
from lollypop.wall_gallery import size_of
from lollypop.wall_ground import GROUNDS, colors_of
from lollypop.wall_icon import pixbuf, wear
from lollypop.wall_letters import KINDS, Painter
from lollypop.wall_news import is_newer
from lollypop.wall_order import AZ
from lollypop.wall_accent import accent, rgb
from lollypop.wall_theme import (
    NAME, TEXT, TEXT2, VERSION, IconButton, icon, rounded)
from lollypop.wall_tiles import (
    Caption, Chapter, Column, Pair, Row, Tile, drawing, one_of)

"""
    The preferences: the names of eight parts at the left, and one of them at
    the right, so that everything can be found on the first screen. A choice
    that changes how the window looks is a picture of the window.
    Drawn first in design/mockups/preferences-2026-12-28/proposal.html
"""

# The parts: their name here, their icon, their title, what is in them
PARTS = (("line", "line", "The line", "Place, the white mark"),
         ("wall", "shape-wall", "The wall", "Covers, letters, colours"),
         ("sound", "volume", "Sound", "Loudness, flowing songs"),
         ("music", "folder", "Your music", "Folders, new music"),
         ("internet", "net", "The internet", "Covers, names, pictures"),
         ("devices", "devices", "Your devices", "Stars and playlists"),
         ("window", "window", "The window", "Closing it, starting again"),
         ("about", "about", "%s %s" % (NAME, VERSION),
          "New versions, the licence"))

# px: a page this wide, a narrower one, and the narrowest
WIDTHS = (1060, 900, 0)
EDGE = (28, 24, 24)
LIST = (264, 228, 208)
GAP = (60, 36, 28)
PAIR = (64, 32, 28)          # between two choices beside each other
SIZES = {"tile": ((180, 112), (148, 94), (130, 82)),
         "mid": ((150, 94), (124, 78), (112, 70)),
         "small": ((84, 70),) * 3,
         "swatch": ((88, 46), (78, 42), (72, 38))}
WIDEST = 1196
ROWS = 660       # so that a switch stands near its words
LETTER = 104     # px of a letter to choose from, and of a square one
SQUARE = 78
PAINTED = 168    # they are painted as they hang on the wall, and made smaller


class SettingsPage(Gtk.ScrolledWindow):
    """
        The preferences, as a page like the others
    """
    __gsignals__ = {
        # What the window has to look at again: "pitch", "ground", "music",
        # "internet". Or what it shall show: "tool", "missing", "equalizer",
        # "licence", "home"
        "changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, library, covers, link, together, gallery):
        """
            Init page
            @param library as Library
            @param covers as Covers
            @param link as Link
            @param together as Together
            @param gallery as Gallery
        """
        Gtk.ScrolledWindow.__init__(self)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.__library = library
        self.__link = link
        self.__together = together
        self.__gallery = gallery
        self.__painter = Painter(covers)
        # For tests: the buttons of each choice, by its title
        self.choices = {}
        # Of the cover that plays, and the ground that shows it
        self.__color = None
        self.__shade = None
        # The parts that have said how things are since the page was opened
        self.__told = set()
        # What gets smaller in a narrow page, what turns with the line, and
        # what needs the internet
        self.__at = None
        self.__least = None
        self.__sized = []
        self.__pairs = []
        self.__turning = []
        self.__needing = []
        self.__list = Gtk.Box.new(Gtk.Orientation.VERTICAL, 2)
        self.__list.set_valign(Gtk.Align.START)
        self.__parts = Gtk.Stack()
        self.__parts.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.__parts.set_transition_duration(120)
        self.__parts.set_vhomogeneous(False)
        self.__body = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 0)
        self.__body.get_style_context().add_class("prefs")
        self.__body.set_margin_top(72)
        # The fullest part just fits a window of 1280 by 800, with the line
        # at the right
        self.__body.set_margin_bottom(22)
        self.__body.pack_start(self.__list, False, False, 0)
        self.__body.pack_start(self.__parts, True, True, 0)
        self.chapters = {}
        for ((name, sign, title, under), make) in zip(PARTS, (
                self.__make_line, self.__make_wall, self.__make_sound,
                self.__make_music, self.__make_internet,
                self.__make_devices, self.__make_window,
                self.__make_about)):
            self.chapters[name] = Chapter(sign, title, under)
            self.__list.add(self.chapters[name])
            part = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
            part.set_margin_top(5)
            head = Gtk.Label(label=title, xalign=0)
            head.get_style_context().add_class("title1")
            part.add(head)
            make(part)
            part.show_all()
            self.__parts.add_named(part, name)
        self.chapters["about"].set_margin_top(18)
        one_of(list(self.chapters.values()))
        for (name, chapter) in self.chapters.items():
            chapter.connect("toggled", self.__on_chapter, name)
        clamp = Handy.Clamp()
        clamp.set_maximum_size(WIDEST)
        clamp.set_tightening_threshold(WIDEST)
        clamp.add(self.__body)
        self.add(clamp)
        # The page goes along when the keyboard leaves what is seen
        clamp.set_focus_vadjustment(self.get_vadjustment())
        self.__fit(len(WIDTHS) - 1)
        self.connect("size-allocate", self.__on_size)
        self.connect("notify::scale-factor", self.__on_side)
        settings = App().settings
        settings.connect("changed::line-side", self.__on_side)
        settings.connect("changed::network-access", self.__on_internet)
        link.connect("changed", lambda x: self.__update_phone())
        self.__on_side()
        self.__on_internet(settings)
        self.__update_phone()
        self.show_all()

    def refresh(self):
        """
            The page is shown: say how things are now
        """
        over = self.get_parent()
        if over is not None and over.get_allocated_width() > 1:
            # Before it is seen, not after
            self.__fit(self.__step_of(over.get_allocated_width()))
        self.tell(App().settings.get_value("news-told").get_string())
        self.__told.clear()
        self.__look_after(self.part)

    def do_get_preferred_width(self):
        """
            What it needs with everything at its smallest. In a wide window
            all of it is large and would need more, and no window can be
            narrower than the widest of its pages, the hidden ones too: with
            the line beside them that was 842 px, where 760 are promised
            @return (int, int)
        """
        (least, natural) = Gtk.ScrolledWindow.do_get_preferred_width(self)
        if self.__at == len(WIDTHS) - 1:
            self.__least = least
        elif self.__least is not None:
            least = min(least, self.__least)
        return (least, natural)

    @property
    def part(self):
        """
            The part that is open
            @return str => see PARTS
        """
        return self.__parts.get_visible_child_name()

    def show_part(self, name):
        """
            Open a part
            @param name as str => see PARTS
        """
        self.chapters[name].set_active(True)

    def step(self, by):
        """
            Go up or down the list of parts
            @param by as int
        """
        names = [part[0] for part in PARTS]
        at = names.index(self.part) + by
        if 0 <= at < len(names):
            self.show_part(names[at])
            self.chapters[names[at]].grab_focus()

    def show_color(self, color):
        """
            Another cover plays: one of the grounds is its colour
            @param color as str
        """
        self.__color = color
        self.__shade.queue_draw()

    def tell(self, version):
        """
            Say it here too when there is a newer version: the message about
            it comes only once
            @param version as str => "": none was told yet
        """
        newer = is_newer(version, VERSION)
        self.chapters["about"].say("%s is out" % version if newer else
                                   PARTS[-1][3])
        self.__newer.title.set_text("%s %s is out" % (NAME, version))
        self.__newer.set_visible(newer)

#######################
# PRIVATE: WHAT IT IS #
# MADE OF             #
#######################
    def __lead(self, part, text):
        """
            What a part is about
            @param part as Gtk.Box
            @param text as str
        """
        label = Gtk.Label(label=text, xalign=0, wrap=True,
                          max_width_chars=64, halign=Gtk.Align.START)
        label.get_style_context().add_class("lead")
        label.set_margin_top(6)
        part.add(label)

    def __group(self, part, title="", wide=ROWS, top=30):
        """
            What belongs together
            @param part as Gtk.Box/None => None: it is put somewhere else
            @param title as str
            @param wide as int/Gtk.Widget => see Column
            @param top as int => px above it
            @return Column
        """
        group = Column(wide)
        group.set_margin_top(top)
        if title:
            label = Gtk.Label(label=title, xalign=0)
            label.get_style_context().add_class("heading")
            label.set_margin_bottom(12)
            group.add(label)
        if part is not None:
            part.add(group)
        return group

    def __pair(self, part, first, second):
        """
            Two groups beside each other, where there is room
            @param part as Gtk.Box
            @param first as Column
            @param second as Column
        """
        # Each brings the room above it along
        pair = Pair(first, second, PAIR[0], 0)
        self.__pairs.append(pair)
        part.add(pair)

    def __choose(self, title, buttons, key, values, done=None):
        """
            One of some buttons counts, and a setting says which
            @param title as str
            @param buttons as [Gtk.RadioButton]
            @param key as str
            @param values as [str/bool] => what each of them stands for
            @param done as callable
        """
        settings = App().settings
        one_of(buttons)

        def show(*ignore):
            value = settings.get_value(key).unpack()
            if value in values:
                buttons[values.index(value)].set_active(True)

        def choose(button, value):
            old = settings.get_value(key)
            if button.get_active() and old.unpack() != value:
                settings.set_value(key, GLib.Variant(old.get_type_string(),
                                                     value))
                if done is not None:
                    done()
        show()
        for (button, value) in zip(buttons, values):
            button.connect("toggled", choose, value)
        settings.connect("changed::" + key, show)
        self.choices[title] = buttons

    def __tiles(self, title, names, kind, key, values, called=None):
        """
            A choice of pictures
            @param title as str
            @param names as [(str, str)] => a drawing, what it says below. A
                   drawing with a "-" at its end turns with the line
            @param kind as str => see SIZES
            @param key as str
            @param values as [str/bool]
            @param called as str => for somebody who only hears it
            @return (Gtk.Box, [Tile])
        """
        box = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 12)
        tiles = []
        for (name, says) in names:
            turns = name.endswith("-")
            tile = Tile(name + "top" if turns else name, says,
                        SIZES[kind][0])
            tile.get_accessible().set_name("%s: %s" % (called or title,
                                                       says))
            if turns:
                self.__turning.append((tile, name))
            if kind == "small":
                tile.get_style_context().add_class("small")
            self.__sized.append((tile.resize, kind))
            tiles.append(tile)
            box.add(tile)
        self.__choose(title, tiles, key, values)
        return (box, tiles)

    def __pictures(self, title, names, kind, key, values, says):
        """
            A choice of pictures with its title and its caption
            @param title as str
            @param names as [(str, str)] => see __tiles
            @param kind as str
            @param key as str
            @param values as [str/bool]
            @param says as [str] => what each of them does
            @return Column
        """
        (box, tiles) = self.__tiles(title, names, kind, key, values)
        group = self.__group(None, title, box)
        group.add(box)
        caption = Caption((tiles, says))
        caption.set_margin_top(12)
        group.add(caption)
        return group

    def __words(self, title, names, key, values, done=None):
        """
            A choice of words beside each other
            @param title as str
            @param names as [str]
            @param key as str
            @param values as [str/bool]
            @param done as callable
            @return (Gtk.Box, [Gtk.RadioButton])
        """
        box = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 0)
        box.get_style_context().add_class("choice")
        buttons = []
        for name in names:
            button = Gtk.RadioButton.new_with_label(None, name)
            button.set_mode(False)
            buttons.append(button)
            box.add(button)
        self.__choose(title, buttons, key, values, done)
        return (box, buttons)

    def __switch(self, rows, title, about, key, called=None):
        """
            Something that is on or off
            @param rows as Gtk.Box
            @param title as str
            @param about as str
            @param key as str
            @param called as str => for somebody who only hears it
            @return Row
        """
        switch = Gtk.Switch()
        App().settings.bind(key, switch, "active",
                            Gio.SettingsBindFlags.DEFAULT |
                            Gio.SettingsBindFlags.NO_SENSITIVITY)
        row = Row(title, about, switch, called)
        rows.add(row)
        return row

    def __button(self, text, done, first=False):
        """
            A button with a word on it
            @param text as str
            @param done as callable
            @param first as bool => the one that matters most
            @return Gtk.Button
        """
        button = Gtk.Button.new_with_label(text)
        button.get_style_context().add_class("pill")
        if first:
            button.get_style_context().add_class("first")
        button.connect("clicked", lambda x: done())
        return button

    def __ask(self, what):
        """
            Something for the window to do
            @param what as str => see the signal
            @return callable
        """
        return lambda: self.emit("changed", what)

    def __needs(self, rows):
        """
            What needs the internet, and goes grey without it
            @param rows as Gtk.Box
            @return Gtk.Box
        """
        box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        box.get_style_context().add_class("needs")
        self.__needing.append(box)
        rows.add(box)
        return box

#######################
# PRIVATE: THE PARTS  #
#######################
    def __make_line(self, part):
        self.__lead(part, "What played, what plays and what comes, each song "
                    "as long as it lasts. The line itself shows every choice "
                    "at once.")
        self.__pair(
            part,
            self.__pictures(
                "Where it is",
                [("place-top", "At the top"), ("place-right", "At the right")],
                "tile", "line-side", ["top", "right"],
                ["Across the top of the window. Time runs to the right.",
                 "Upright at the right side: a wide screen has more room "
                 "there. Time runs down, and the names read like the spines "
                 "of records."]),
            self.__pictures(
                "The white mark",
                [("mark-runs-", "Runs along"),
                 ("mark-stays-", "Stays in the middle")],
                "tile", "line-centred", [False, True],
                ["The mark runs along the songs. Star, back, play, next and "
                 "mix are at the top right.",
                 "The mark stays in the middle with play and pause on it, "
                 "and the songs go by under it: pull them to choose the "
                 "moment. The buttons at the top go away; a right click on a "
                 "song has the rest."]))

    def __make_wall(self, part):
        rows = self.__group(part, wide=760, top=14)
        (box, buttons) = self.__words(
            "The size of the covers", ["One for all", "Each shape its own"],
            "one-size", [True, False], self.__ask("pitch"))
        rows.add(Row("The size of the covers", Caption((buttons, [
            "The wall, the shelves and the other shapes share one size.",
            "The wall, the shelves and each of the other shapes keep a size "
            "of their own."])), box))
        # The size itself is changed where one sees it
        where = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 16)
        where.get_style_context().add_class("where")
        where.set_margin_top(4)
        self.__where = (Gtk.Image(), Gtk.Label(xalign=0, wrap=True))
        where.pack_start(self.__where[0], False, False, 0)
        where.pack_start(self.__where[1], True, True, 0)
        show = self.__button("Show me", self.__ask("tool"))
        show.set_valign(Gtk.Align.CENTER)
        show.get_accessible().set_description(
            "Goes to the wall and opens the tool there")
        where.pack_start(show, False, False, 0)
        rows.add(where)
        self.__make_letters(part)
        self.__pair(
            part, self.__make_grounds(),
            self.__pictures(
                "Behind the artwork",
                [("art-cover", "The cover's light"),
                 ("art-artist", "The artist")],
                "mid", "stage-ground", ["cover", "artist"],
                ["The arrow in the middle at the top rolls the artwork down "
                 "over the wall. Behind it glows the cover's own light.",
                 "The arrow in the middle at the top rolls the artwork down "
                 "over the wall. Behind it stands a photograph of the "
                 "artist, where there is one."]))

    def __make_letters(self, part):
        """
            The letters between the covers: how they are painted, and how
            wide they are. Beside them, where there is room: what stands
            where a cover is missing
            @param part as Gtk.Box
        """
        title = "The letters between the covers"
        box = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 4)
        box.set_valign(Gtk.Align.END)
        letters = []
        self.__letters = {}
        for (kind, name) in KINDS:
            button = Gtk.RadioButton()
            button.set_mode(False)
            button.get_style_context().add_class("letter")
            button.get_accessible().set_name("%s letters" % name)
            inside = Gtk.Box.new(Gtk.Orientation.VERTICAL, 5)
            self.__letters[kind] = Gtk.Image()
            inside.add(self.__letters[kind])
            inside.add(Gtk.Label(label=name))
            button.add(inside)
            letters.append(button)
            box.add(button)
        self.__choose(title, letters, "wall-letters",
                      [kind for (kind, name) in KINDS])
        (widths, tiles) = self.__tiles(
            "How wide the letters are", [("thin", "Thin"),
                                         ("square", "Square")],
            "small", "wall-letters-square", [False, True])
        App().settings.connect("changed::wall-letters-square",
                               self.__on_square)
        widths.set_valign(Gtk.Align.END)
        self.__size_letters()
        row = Pair(box, widths, 32, 14)
        group = self.__group(None, title, row)
        group.add(row)
        self.__pair(part, group, self.__pictures(
            "Where a cover is missing",
            [("missing-desktop", "Your desktop's colour"),
             ("missing-grey", "Grey")],
            "small", "wall-missing", ["desktop", "grey"],
            ["Tiles in shades of your desktop's accent colour, with the "
             "record's name large on them. Buttons that are switched on "
             "take the colour too.",
             "A grey tile with the record's name. What is chosen is white."]))
        where = "Where the covers hang by name; by date they are the months. "
        caption = Caption(
            (letters, [where + ("This one is the same for every letter."
                                if kind == "plain" else
                                "Each is made of the records behind it.")
                       for (kind, name) in KINDS]),
            (tiles, ["A thin strip before its covers.",
                     "A square as large as a cover. On shelves the letters "
                     "stay thin."]))
        caption.set_margin_top(10)
        group.add(caption)

    def __make_grounds(self):
        """
            The colours behind everything
            @return Column
        """
        title = "The colour behind everything"
        grid = Gtk.Grid(column_spacing=10, row_spacing=12)
        swatches = []
        for (i, (name, says, colors)) in enumerate(GROUNDS):
            button = Gtk.RadioButton()
            button.set_mode(False)
            button.get_style_context().add_class("swatch")
            button.get_accessible().set_name("%s: %s" % (title, says))
            inside = Gtk.Box.new(Gtk.Orientation.VERTICAL, 6)
            area = Gtk.DrawingArea()
            area.connect("draw", self.__on_draw_swatch, name, button)
            # The chosen one is framed in the colour of what is chosen
            told = accent.connect("changed", lambda x, a=area: a.queue_draw())
            area.connect("destroy", lambda a, t=told: accent.disconnect(t))
            button.connect("state-flags-changed",
                           lambda b, flags, a: a.queue_draw(), area)
            self.__sized.append((lambda size, a=area: a.set_size_request(
                *size), "swatch"))
            if not colors:
                self.__shade = area
            inside.add(area)
            inside.add(Gtk.Label(label=says))
            button.add(inside)
            swatches.append(button)
            grid.attach(button, i % 4, i // 4, 1, 1)
        self.__choose(title, swatches, "wall-ground",
                      [ground[0] for ground in GROUNDS],
                      self.__ask("ground"))
        group = self.__group(None, title, grid)
        group.add(grid)
        caption = Caption((swatches, [
            "One colour over the whole window." if colors else
            "The light of the cover that plays: it changes with the music."
            for (name, says, colors) in GROUNDS]))
        caption.set_margin_top(12)
        group.add(caption)
        return group

    def __make_sound(self, part):
        rows = self.__group(part, top=22)
        settings = App().settings

        def flow(seconds):
            on = seconds >= 1
            settings.set_boolean("transitions", on)
            settings.set_boolean("transitions-party-only", False)
            if on:
                settings.set_value("transitions-duration", GLib.Variant(
                    "i", int(seconds) * 1000))
            App().player.update_crossfading()

        def say(seconds):
            return "%d s" % seconds if seconds >= 1 else "off"
        flows = settings.get_value("transitions").get_boolean() and\
            not settings.get_value("transitions-party-only").get_boolean()
        box = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 14)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 12, 1)
        scale.set_draw_value(False)
        scale.set_size_request(210, -1)
        scale.get_style_context().add_class("volume")
        scale.set_value(settings.get_value("transitions-duration").get_int32()
                        / 1000 if flows else 0)
        label = Gtk.Label(label=say(scale.get_value()), xalign=1,
                          width_chars=5)
        label.get_style_context().add_class("about")
        scale.connect("value-changed", lambda s: (
            label.set_text(say(s.get_value())), flow(s.get_value())))
        box.add(label)
        box.add(scale)
        title = "Songs flow into each other"
        scale.get_accessible().set_name(title)
        rows.add(Row(title, "The next one begins while the last one fades.",
                     box))

        def even():
            for plugin in App().player.plugins:
                plugin.build_audiofilter()
            App().player.reload_track()
        title = "Even out loudness"
        rows.add(Row(title, "For songs whose files say how loud they are "
                     "(ReplayGain).", self.__words(
                         title, ["Off", "By song", "By album"],
                         "replay-gain", ["none", "track", "album"], even)[0]))
        equalizer = Row("Equalizer", " ", self.__button(
            "Open", self.__ask("equalizer")))
        rows.add(equalizer)
        equalizer.connect("map", lambda x: equalizer.tell(
            (said(settings.get_value("equalizer"),
                  settings.get_value("equalizer-enabled")), True),
            ("The wall in eighteen columns, to pull up and down.", False)))

    def __make_music(self, part):
        self.__lead(part, "The folders it lies in.")
        self.__folders = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        self.__group(part, "Folders").add(self.__folders)
        rows = self.__group(part, "New music")
        self.__switch(rows, "Look for it when I start", "On, what you add "
                      "while %s is open shows up by itself, too." % NAME,
                      "auto-update", "Look for new music when I start")
        rows.add(Row("Look now", "If something is missing.", self.__button(
            "Look", lambda: App().scanner.update(ScanType.FULL))))

    def __make_internet(self, part):
        self.__lead(part, "%s plays without it. It goes online only for what "
                    "is on this page." % NAME)
        rows = self.__group(part, top=26)
        self.__net = self.__switch(rows, "Use the internet", " ",
                                   "network-access")
        self.__net.get_style_context().add_class("large")
        needs = self.__needs(rows)
        self.__missing = Row(
            "Covers and names that are missing", " ",
            self.__button("Look them up", self.__ask("missing"), True))
        needs.add(self.__missing)
        portraits = self.__switch(needs, "Pictures of the artists", " ",
                                  "artist-pictures")

        def counted(artists, missing):
            about = "The others are looked for while %s is open: "\
                "MusicBrainz is asked with a name and a song or two, the "\
                "pictures come from Wikimedia Commons, %s at most." % (
                    NAME, size_of(missing)) if missing else ""
            portraits.tell(("%d of %d artists have one." % (
                artists - missing, artists), True),
                (self.__gallery.said or about, False))

        def update(*ignore):
            if portraits.get_mapped():
                self.__gallery.count(counted)
        self.__gallery.connect("changed", update)
        portraits.connect("map", update)

        def switched(*ignore):
            App().settings.set_value("artist-pictures-offered",
                                     GLib.Variant("b", True))
            self.__gallery.stop()
            self.__gallery.start()
            update()
        App().settings.connect("changed::artist-pictures", switched)
        self.__make_news(needs)
        self.__switch(rows, "Write covers and names into the music files too",
                      "Then the phone and other players show them as well. "
                      "Off, they are only kept here and no file changes.",
                      "write-names").set_margin_top(14)
        note = Gtk.Label(label="Covers and names are looked up at "
                         "MusicBrainz, a free encyclopaedia of music that "
                         "anyone can add to. Where it doesn't know a record "
                         "of yours, a button opens its form in your browser, "
                         "filled in.", xalign=0, wrap=True,
                         max_width_chars=66, halign=Gtk.Align.START)
        note.get_style_context().add_class("note")
        note.set_margin_top(22)
        part.add(note)

    def __make_news(self, rows):
        """
            It has two places: beside the version, where one looks for it,
            and on the page that says everything that goes online
            @param rows as Gtk.Box
        """
        self.__switch(rows, "Tell me when there's a new version",
                      "Off, %s never asks. On, it asks GitHub once a day at "
                      "most, and only tells you: it downloads and installs "
                      "nothing." % NAME, "tell-news")

    def __make_devices(self, part):
        self.__lead(part, "Stars and playlists, the same on all of them. "
                    "There are two ways.")
        rows = self.__way(part, "devices")
        self.__switch(rows, "Through the music folder", "It has to be the "
                      "same folder on all of them: Syncthing, Nextcloud and "
                      "the like do that. Each device writes one small file "
                      "there, in a hidden folder called .canzone, and reads "
                      "the others'. Nothing goes over the internet by "
                      "itself.", "together", "Keep stars and playlists the "
                      "same through the music folder")
        agree = self.__button("Bring them together", self.__together.agree)
        agree.set_no_show_all(True)
        stands = Row("", " ", agree)
        stands.get_style_context().add_class("after")
        rows.add(stands)

        def update(*ignore):
            on = self.__together.is_on
            stands.tell((self.__together.said if on and
                         self.__together.said else
                         "Looking\u2026" if on else "Off.", True))
            agree.set_visible(on and bool(self.__together.asks))

        def switched(*ignore):
            if self.__together.is_on:
                # Two ways of agreeing would undo each other
                App().settings.set_value("phone-sync",
                                         GLib.Variant("b", False))
                self.__together.start()
            else:
                self.__together.stop()
            update()

        def plugged(settings, *ignore):
            # The other way round: whoever switches the phone's way on by
            # hand has chosen, and the music folder's way goes off
            if settings.get_value("phone-sync") and\
                    settings.get_value("together"):
                settings.set_value("together", GLib.Variant("b", False))
        self.__together.connect("changed", update)
        App().settings.connect("changed::together", switched)
        App().settings.connect("changed::phone-sync", plugged)
        update()
        rows = self.__way(part, "cable")
        self.__sync = self.__button("Look at the phone", self.__on_sync)
        rows.add(Row("A phone on its cable", "For an Android phone whose "
                     "player keeps its lists in the Music folder, as "
                     "Sony's does.", self.__sync))
        self.__phone = Row("", " ")
        self.__phone.get_style_context().add_class("after")
        rows.add(self.__phone)
        self.__unknown = Gtk.Expander(label="Songs that aren't here")
        self.__unknown.get_style_context().add_class("about")
        self.__unknown.set_no_show_all(True)
        self.__names = Gtk.Label(xalign=0, wrap=True, selectable=True,
                                 wrap_mode=Pango.WrapMode.WORD_CHAR)
        self.__names.show()
        self.__unknown.add(self.__names)
        rows.add(self.__unknown)
        self.__switch(rows, "Whenever it is plugged in", "By itself, after "
                      "the first time.", "phone-sync")

    def __way(self, part, sign):
        """
            One way of keeping devices the same, behind its icon
            @param part as Gtk.Box
            @param sign as str
            @return Gtk.Box => for its rows
        """
        across = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 16)
        image = Gtk.Image()
        image.get_style_context().add_class("way")
        image.set_size_request(40, 40)
        image.set_valign(Gtk.Align.START)
        image.set_margin_top(6)

        def draw(*ignore):
            image.set_from_surface(icon(sign, 22, TEXT2,
                                        image.get_scale_factor(),
                                        image.get_window()))
        image.connect("notify::scale-factor", draw)
        draw()
        across.pack_start(image, False, False, 0)
        rows = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        across.pack_start(rows, True, True, 0)
        self.__group(part).add(across)
        return rows

    def __make_window(self, part):
        rows = self.__group(part, top=22)
        self.__switch(rows, "Go on playing when I close it",
                      "The desktop widget and the keyboard still work it.",
                      "background-mode")
        self.__switch(rows, "Start where I left off", "The same song, at "
                      "the same place, with what followed.", "save-state")
        self.__switch(rows, "Show each new song in a corner of the screen",
                      "For a few seconds, while you work in another window, "
                      "with buttons to go back, stop and go on. Nothing of "
                      "it stays in your notifications.", "song-strip")
        self.__make_icons(part)

    def __make_icons(self, part):
        """
            Canzone's icon, with its tile or without
            @param part as Gtk.Box
        """
        title = "Its icon in the menu"
        box = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 14)
        buttons = []
        for (alone, says) in ((False, "On a dark tile"),
                              (True, "The petals alone")):
            button = Gtk.RadioButton()
            button.set_mode(False)
            button.get_style_context().add_class("tile")
            # Its petals are orange, yellow and red, and a desktop's colour
            # may be one of them: chosen on a colour, it keeps its dark
            # ground and gets a frame
            button.get_style_context().add_class("petals")
            inside = Gtk.Box.new(Gtk.Orientation.VERTICAL, 8)
            image = Gtk.Image()
            image.get_style_context().add_class("picture")
            image.set_size_request(112, 92)

            def draw(image, *ignore, alone=alone):
                # Anew on a screen of another fineness
                scale = max(1, image.get_scale_factor())
                image.set_from_surface(Gdk.cairo_surface_create_from_pixbuf(
                    pixbuf(alone, 64 * scale), scale, None))
            image.connect("notify::scale-factor", draw)
            draw(image)
            inside.add(image)
            inside.add(Gtk.Label(label=says))
            button.add(inside)
            button.get_accessible().set_name("%s: %s" % (title, says))
            buttons.append(button)
            box.add(button)

        def wear_it():
            try:
                wear(App().settings.get_value("icon-alone").get_boolean())
                Gtk.IconTheme.get_default().rescan_if_needed()
            except Exception as e:
                Logger.error("SettingsPage::__make_icons(): %s", e)
        self.__choose(title, buttons, "icon-alone", [False, True], wear_it)
        group = self.__group(part, title, box)
        group.add(box)
        caption = Caption((buttons, [
            "As it came.",
            "Without the dark tile behind it. Your desktop may show it only "
            "after you have logged in again."]))
        caption.set_margin_top(12)
        group.add(caption)

    def __make_about(self, part):
        self.__lead(part, "Free software: use it, share it, change it, under "
                    "the GNU GPL, version 3 or later.")
        rows = self.__group(part)
        self.__newer = Row(" ", "Its page says what is new, and has the file "
                           "to download.", self.__button(
                               "Its page", self.__ask("home"), True),
                           "The page of the new version")
        self.__newer.show_all()
        self.__newer.set_no_show_all(True)
        self.__newer.hide()
        rows.add(self.__newer)
        self.__make_news(self.__needs(rows))
        self.__off = Row("", " ")
        self.__off.get_style_context().add_class("after")
        self.__off.tell(("The internet is switched off: see \u201cThe "
                         "internet\u201d.", True))
        self.__off.show_all()
        self.__off.set_no_show_all(True)
        rows.add(self.__off)
        rows.add(Row("Made from Lollypop",
                     "The engine under the wall is Lollypop 1.4.49 by "
                     "C\u00e9dric Bellegarde and others. Covers and names: "
                     "MusicBrainz and the Cover Art Archive. Photographs: "
                     "Wikimedia Commons."))
        rows.add(Row("\u00a9 2014\u20132026 C\u00e9dric Bellegarde and "
                     "others, \u00a9 2026 Digital Enchanter",
                     "It comes with no warranty at all. The licence says "
                     "what you may do with it: nearly everything, as long as "
                     "those you give it to may do the same.",
                     self.__button("The licence", self.__ask("licence"))))
        rows.add(Row("Its page", "News, the newest version, and its source.",
                     self.__button("Open", self.__ask("home"))))

#######################
# PRIVATE: ROOM       #
#######################
    def __step_of(self, wide):
        """
            Which of the three sizes a page takes
            @param wide as int => px
            @return int
        """
        return next(i for (i, least) in enumerate(WIDTHS) if wide >= least)

    def __on_size(self, widget, allocation):
        step = self.__step_of(allocation.width)
        if step != self.__at:
            GLib.idle_add(self.__fit, step)

    def __fit(self, step):
        """
            Make everything as large as there is room for
            @param step as int
            @return bool => False: once is enough
        """
        if step == self.__at:
            return False
        self.__at = step
        # The names begin where their light square does, not its frame
        self.__body.set_margin_start(EDGE[step] - 8)
        self.__body.set_margin_end(EDGE[step])
        self.__body.set_spacing(GAP[step])
        self.__list.set_size_request(LIST[step] + 8, -1)
        for (resize, kind) in self.__sized:
            resize(SIZES[kind][step])
        for pair in self.__pairs:
            pair.set_gap(PAIR[step])
        return False

#######################
# PRIVATE: CHANGES    #
#######################
    def __on_chapter(self, chapter, name):
        """
            Another part was chosen
            @param chapter as Chapter
            @param name as str
        """
        if not chapter.get_active():
            return
        self.__parts.set_visible_child_name(name)
        self.get_vadjustment().set_value(0)
        if self.get_mapped():
            self.__look_after(name)

    def __look_after(self, name):
        """
            A part is seen: say how things are now. What takes time is only
            done for the part that is open
            @param name as str
        """
        if name in self.__told:
            return
        self.__told.add(name)
        if name == "wall":
            Thread(target=self.__paint_again, daemon=True).start()
        elif name == "music":
            self.__update_folders()
        elif name == "internet":
            self.__missing.tell(("Counting\u2026", False))
            Thread(target=self.__count, daemon=True).start()
        elif name == "devices":
            self.__update_phone()

    def __on_side(self, *ignore):
        """
            The line lies across the top or stands at the right: the drawings
            turn with it, and the tool is somewhere else
        """
        right = App().settings.get_value("line-side").get_string() == "right"
        side = "right" if right else "top"
        for (tile, name) in self.__turning:
            tile.set_drawing(name + side)
        (image, label) = self.__where
        image.set_from_surface(drawing(
            "tool-" + side, 62, ("#17181c", TEXT2, "#ffffff"),
            self.get_scale_factor(), self.get_window()))
        label.set_text("You change it in the tool at the %s. The shelves, "
                       "the other shapes and the order are there too." % (
                           "bottom right of the wall" if right else
                           "wall's right edge"))

    def __on_internet(self, settings, *ignore):
        """
            It was switched on or off
            @param settings as Settings
        """
        on = settings.get_value("network-access").get_boolean()
        for box in self.__needing:
            box.set_sensitive(on)
        self.__off.set_visible(not on)
        self.__net.tell(("For covers and names when you look them up, here "
                         "or on your phone. For pictures of the artists, also "
                         "behind the artwork, and for news of a new version, "
                         "if you chose them. Never by itself.", False),
                        ("" if on else "It is off: nothing goes online.",
                         True))
        if ignore:
            self.emit("changed", "internet")

    def __update_folders(self):
        """
            Show the music folders and those left out
        """
        for child in self.__folders.get_children():
            child.destroy()
        settings = App().settings
        uris = list(settings.get_music_uris())
        left = list(settings.get_value("left-out-folders"))

        def keep(key, values):
            settings.set_value(key, GLib.Variant("as", values))
            self.__update_folders()
            self.emit("changed", "music")
            if key == "music-uris":
                App().scanner.update(ScanType.FULL)

        def line(sign, text, about, tip, done):
            row = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 14)
            row.set_size_request(-1, 46)
            image = Gtk.Image()

            def draw(image, *ignore):
                # Anew on a screen of another fineness
                image.set_from_surface(icon(sign, 22, TEXT2,
                                            image.get_scale_factor(),
                                            image.get_window()))
            image.connect("notify::scale-factor", draw)
            draw(image)
            row.pack_start(image, False, False, 0)
            name = Gtk.Label(label=text, xalign=0,
                             ellipsize=Pango.EllipsizeMode.MIDDLE)
            name.get_style_context().add_class("setting")
            if about:
                name.get_style_context().add_class("off")
            row.pack_start(name, False, True, 0)
            under = Gtk.Label(label=about, xalign=0)
            under.get_style_context().add_class("about")
            row.pack_start(under, False, False, 0)
            if done is not None:
                button = IconButton("close", tip, 18)
                button.connect("clicked", lambda x: done())
                row.pack_end(button, False, False, 0)
            self.__folders.add(row)
        home = path.expanduser("~")
        for uri in uris:
            name = unquote(uri[7:]) if uri.startswith("file://") else uri
            if name.startswith(home + "/"):
                name = "~" + name[len(home):]
            line("folder", name, "", "Take this folder out of the player. "
                 "Its files stay", (lambda u=uri: keep("music-uris", [
                     x for x in uris if x != u])) if len(uris) > 1 else None)
        for name in left:
            line("folder-off", name, "not on the wall, but the search finds "
                 "it", "Show it on the wall again",
                 lambda n=name: keep("left-out-folders", [
                     x for x in left if x != n]))
        buttons = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 10)
        buttons.set_margin_top(12)

        def add_folder():
            for uri in self.__ask_folder("Which folder has music in it?",
                                         uris[0] if uris else None):
                if uri not in uris:
                    keep("music-uris", uris + [uri])

        def leave_out():
            for uri in self.__ask_folder("Which folder should stay off the "
                                         "wall?", uris[0] if uris else None):
                for root in uris:
                    inside = unquote(uri[len(root.rstrip("/")) + 1:])
                    if uri.startswith(root.rstrip("/") + "/") and inside\
                            not in left:
                        keep("left-out-folders", left + [inside])
                # Nothing changes for a folder that lies elsewhere, or is a
                # music folder itself: say why, or it looks like a fault
                if not any(uri.startswith(root.rstrip("/") + "/")
                           for root in uris):
                    said.show()
        buttons.add(self.__button("Add a folder", add_folder))
        buttons.add(self.__button("Leave one off the wall", leave_out))
        self.__folders.add(buttons)
        said = Gtk.Label(label="Only folders inside your music folders can "
                         "be left off.", xalign=0, wrap=True)
        said.get_style_context().add_class("about")
        said.set_margin_top(6)
        said.set_no_show_all(True)
        self.__folders.add(said)
        self.__folders.show_all()

    def __ask_folder(self, title, start):
        """
            Let one choose a folder
            @param title as str
            @param start as str/None => uri
            @return [str] => its uri, or nothing
        """
        chooser = Gtk.FileChooserNative.new(
            title, self.get_toplevel(), Gtk.FileChooserAction.SELECT_FOLDER,
            "Take it", "Cancel")
        if start is not None:
            chooser.set_current_folder_uri(start)
        answer = chooser.run()
        uri = chooser.get_uri()
        chooser.destroy()
        return [uri.rstrip("/")] if answer == Gtk.ResponseType.ACCEPT and\
            uri else []

    def __count(self):
        """
            How much is missing. Not in the window's own thread
        """
        SqlCursor.add(App().db)
        try:
            wanting = self.__library.wanting()
        except Exception as e:
            Logger.error("SettingsPage::__count(): %s", e)
            wanting = []
        finally:
            SqlCursor.remove(App().db)
        covers = len([w for w in wanting if w[0] == "cover"])
        GLib.idle_add(self.__counted, covers, len(wanting) - covers)

    def __counted(self, covers, names):
        """
            Say what is missing
            @param covers as int
            @param names as int
        """
        parts = []
        if covers:
            parts.append("%d without a cover" % covers)
        if names:
            parts.append("%d without an artist or an album" % names)
        self.__missing.tell(
            (" and ".join(parts) + "." if parts else "Nothing is missing.",
             True),
            ("You see what is found before anything changes. Right-click a "
             "cover to look up only that one." if parts else
             "Right-click a cover to look for a better one.", False))
        return False

    def __on_draw_swatch(self, widget, cr, name, button):
        """
            Show a ground small
            @param widget as Gtk.DrawingArea
            @param cr as cairo.Context
            @param name as str => see GROUNDS
            @param button as Gtk.RadioButton => it is on this one
        """
        (w, h) = (widget.get_allocated_width(), widget.get_allocated_height())
        colors = colors_of(name, self.__color)
        rounded(cr, 1.5, 1.5, w - 3, h - 3, 8)
        if len(colors) == 1:
            cr.set_source_rgb(*(v / 255 for v in colors[0]))
        else:
            slope = cairo.LinearGradient(0, 0, w, h)
            for (i, color) in enumerate(colors):
                slope.add_color_stop_rgb(i / (len(colors) - 1),
                                         *(v / 255 for v in color))
            cr.set_source(slope)
        cr.fill_preserve()
        (on, near) = (button.get_active(), button.get_state_flags() &
                      Gtk.StateFlags.PRELIGHT)
        cr.set_source_rgba(*(rgb(accent.marked[0]) if on and
                             accent.is_chosen else (1, 1, 1)),
                           0.94 if on else 0.5 if near else 0.2)
        cr.set_line_width(3 if on else 2)
        cr.stroke()
        if name == "cover":
            cr.set_source_surface(icon("albums", 24, TEXT,
                                       self.get_scale_factor(),
                                       self.get_window()),
                                  (w - 24) / 2, (h - 24) / 2)
            cr.paint()

    @property
    def __are_square(self):
        return App().settings.get_value("wall-letters-square").get_boolean()

    def __size_letters(self):
        """
            As much room as the letters to choose from need
        """
        (wide, high) = (SQUARE, SQUARE) if self.__are_square else (
            round(LETTER * THIN), LETTER)
        for picture in self.__letters.values():
            picture.clear()
            picture.set_size_request(wide, high)

    def __on_square(self, *ignore):
        """
            Thin letters, or square ones
        """
        self.__size_letters()
        Thread(target=self.__paint_again, daemon=True).start()

    def __paint_again(self):
        SqlCursor.add(App().db)
        try:
            self.__paint_letters()
        except Exception as e:
            Logger.error("SettingsPage::__paint_again(): %s", e)
        finally:
            SqlCursor.remove(App().db)

    def __paint_letters(self):
        """
            The letters to choose from, painted with one's own records: the
            one most of them stand behind. Not in the window's own thread
        """
        marks = [t for t in self.__library.page("recent", AZ, True)
                 if t.kind == "mark" and "A" <= t.name <= "Z"]
        if not marks:
            return
        mark = max(marks, key=lambda t: t.count)
        scale = self.get_scale_factor()
        square = self.__are_square

        def show(kind, pixbuf):
            # Meanwhile the others may have been asked for
            if square == self.__are_square:
                self.__letters[kind].set_from_surface(
                    Gdk.cairo_surface_create_from_pixbuf(
                        pixbuf, scale, self.get_window()))
        high = (SQUARE if square else LETTER) * scale
        big = max(PAINTED, high)
        thin = 1 if square else THIN
        for (kind, name) in KINDS:
            image = self.__painter.pixbuf(mark, big, kind, thin)
            image = image.new_subpixbuf(0, 0, round(big * thin), big)\
                .scale_simple(round(high * thin), high,
                              GdkPixbuf.InterpType.BILINEAR)
            GLib.idle_add(show, kind, image)

    def __on_sync(self):
        if self.__link.changes is not None:
            self.__link.bring_together()
        else:
            self.__link.look()

    def __update_phone(self):
        """
            Say how it stands with the phone
        """
        link = self.__link
        self.__phone.tell((link.said or (
            "Last the same %s." % link.last if link.last else
            "Plug it in and have a look first: nothing changes before you "
            "say so."), True))
        self.__sync.set_sensitive(not link.is_busy)
        self.__sync.set_label("Bring them together" if link.changes
                              is not None else "Bring together now"
                              if link.last else "Look at the phone")
        context = self.__sync.get_style_context()
        (context.add_class if link.changes is not None else
         context.remove_class)("first")
        lines = [line.rsplit("/", 1)[-1] + "   (" + name + ")"
                 for (name, lines) in link.unknown.items() for line in lines]
        self.__unknown.set_visible(bool(lines))
        self.__names.set_text("\n".join(lines))
