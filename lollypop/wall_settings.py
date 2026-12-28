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
from gi.repository import Gdk, GLib, GObject, Gtk, Handy, Pango

from os import path
from threading import Thread
from urllib.parse import unquote

from lollypop.define import App, ScanType
from lollypop.logger import Logger
from lollypop.sqlcursor import SqlCursor
from lollypop.wall_canvas import THIN
from lollypop.wall_gallery import size_of
from lollypop.wall_ground import GROUNDS, colors_of
from lollypop.wall_letters import KINDS, Painter
from lollypop.wall_order import AZ
from lollypop.wall_theme import (
    NAME, REST, TEXT, VERSION, IconButton, icon, rgb, rounded)


LETTER = 150      # px of a letter to choose from: as high as on the wall
SQUARE = 100      # and of a square one, that five have room
SWATCH = (128, 64)


class SettingsPage(Gtk.ScrolledWindow):
    """
        The preferences, as a page like the others: what they are about on
        the left, what one can change on the right
    """
    __gsignals__ = {
        # What the window has to look at again: "pitch", "music", "sync",
        # "missing", "equalizer", "home"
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
        # For tests: the buttons of each choice, by its title
        self.choices = {}
        self.__covers = covers
        self.__link = link
        self.__together = together
        self.__gallery = gallery
        self.__tiles = []
        # Of the cover that plays
        self.color = None
        self.__box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        self.__box.set_margin_top(76)
        self.__box.set_margin_bottom(80)
        self.__box.set_margin_start(28)
        self.__box.set_margin_end(28)
        clamp = Handy.Clamp()
        clamp.set_maximum_size(1040)
        clamp.set_tightening_threshold(900)
        clamp.add(self.__box)
        self.add(clamp)
        for make in (self.__make_music, self.__make_covers, self.__make_wall,
                     self.__make_line, self.__make_stage, self.__make_sound,
                     self.__make_together, self.__make_phone,
                     self.__make_window, self.__make_about):
            make()
        link.connect("changed", lambda x: self.__update_phone())
        self.show_all()
        self.__update_phone()

    def refresh(self, tiles):
        """
            The page is shown: say how things are now
            @param tiles as [Tile] => for the look at the covers' size
        """
        self.__tiles = [t for t in tiles if t.is_music][:24]
        self.__update_folders()
        self.__update_phone()
        self.__example.queue_draw()
        self.__missing.set_text("Counting\u2026")

        def count():
            SqlCursor.add(App().db)
            try:
                self.__paint_letters()
            except Exception as e:
                Logger.error("SettingsPage::refresh(): %s", e)
            try:
                wanting = self.__library.wanting()
            except Exception as e:
                Logger.error("SettingsPage::refresh(): %s", e)
                wanting = []
            finally:
                SqlCursor.remove(App().db)
            covers = len([w for w in wanting if w[0] == "cover"])
            GLib.idle_add(self.__counted, covers, len(wanting) - covers)
        Thread(target=count, daemon=True).start()

#######################
# PRIVATE: THE PARTS  #
#######################
    def __section(self, title, about):
        """
            A part of the page
            @param title as str
            @param about as str
            @return Gtk.Box => for its rows
        """
        part = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 48)
        part.set_margin_bottom(46)
        words = Gtk.Box.new(Gtk.Orientation.VERTICAL, 6)
        words.set_size_request(270, -1)
        for (text, style) in ((title, "title2"), (about, "about")):
            label = Gtk.Label(label=text, xalign=0, wrap=True,
                              max_width_chars=30, width_chars=30)
            label.get_style_context().add_class(style)
            words.add(label)
        part.pack_start(words, False, False, 0)
        rows = Gtk.Box.new(Gtk.Orientation.VERTICAL, 18)
        part.pack_start(rows, True, True, 0)
        self.__box.add(part)
        return rows

    def __row(self, rows, title, about="", control=None):
        """
            Something to change
            @param rows as Gtk.Box
            @param title as str
            @param about as str
            @param control as Gtk.Widget
            @return Gtk.Label => what it says about it
        """
        row = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 24)
        words = Gtk.Box.new(Gtk.Orientation.VERTICAL, 3)
        words.set_valign(Gtk.Align.CENTER)
        name = Gtk.Label(label=title, xalign=0, wrap=True)
        name.get_style_context().add_class("setting")
        words.add(name)
        under = Gtk.Label(label=about, xalign=0, wrap=True,
                          max_width_chars=62)
        under.get_style_context().add_class("about")
        under.set_no_show_all(not about)
        words.add(under)
        row.pack_start(words, True, True, 0)
        if control is not None:
            control.set_valign(Gtk.Align.CENTER)
            control.get_accessible().set_name(title)
            row.pack_end(control, False, False, 0)
        rows.add(row)
        return under

    def __switch(self, rows, title, about, key, done=None, turned=False):
        """
            Something that is on or off
            @param rows as Gtk.Box
            @param title as str
            @param about as str
            @param key as str => the setting
            @param done as callable => (bool)
            @param turned as bool => the setting says the opposite
            @return Gtk.Switch
        """
        switch = Gtk.Switch()
        switch.set_active(App().settings.get_value(key).get_boolean() !=
                          turned)

        def on_change(widget, *ignore):
            App().settings.set_boolean(key, widget.get_active() != turned)
            if done is not None:
                done(widget.get_active())
        switch.connect("notify::active", on_change)
        switch.about = self.__row(rows, title, about, switch)
        return switch

    def __choice(self, rows, title, about, names, at, done):
        """
            One of a few
            @param rows as Gtk.Box
            @param title as str
            @param about as str
            @param names as [str]
            @param at as int
            @param done as callable => (int)
        """
        box = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 0)
        box.get_style_context().add_class("choice")
        first = None
        for (i, name) in enumerate(names):
            button = Gtk.RadioButton.new_with_label_from_widget(first, name)
            button.set_mode(False)
            first = first or button
            button.set_active(i == at)
            button.connect("toggled", lambda b, n: b.get_active() and
                           done(n), i)
            box.add(button)
        self.choices[title] = box.get_children()
        self.__row(rows, title, about, box)

    def __slider(self, rows, title, about, ends, value, say, done):
        """
            Something with a size
            @param rows as Gtk.Box
            @param title as str
            @param about as str
            @param ends as (float, float, float) => least, most, step
            @param value as float
            @param say as callable => (float), what the value means
            @param done as callable => (float)
        """
        box = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 14)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, *ends)
        scale.set_draw_value(False)
        scale.set_size_request(210, -1)
        scale.get_style_context().add_class("volume")
        scale.set_value(value)
        label = Gtk.Label(label=say(value), xalign=1, width_chars=9)
        label.get_style_context().add_class("about")

        def on_change(widget):
            label.set_text(say(widget.get_value()))
            done(widget.get_value())
        scale.connect("value-changed", on_change)
        box.add(label)
        box.add(scale)
        self.__row(rows, title, about, box)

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

    def __make_music(self):
        rows = self.__section("Your music", "The folders it lies in. What "
                              "you add to them shows up here by itself.")
        self.__folders = Gtk.Box.new(Gtk.Orientation.VERTICAL, 2)
        rows.add(self.__folders)
        self.__switch(rows, "Look for new music when I start", "",
                      "auto-update")
        self.__row(rows, "Look now", "If something is missing.",
                   self.__button("Look", lambda: App().scanner.update(
                       ScanType.FULL)))

    def __make_covers(self):
        rows = self.__section(
            "Covers and names", "Looked up at MusicBrainz, a free "
            "encyclopaedia of music that anyone can add to.")
        self.__missing = self.__row(
            rows, "Fill in what is missing", "Counting\u2026",
            self.__button("Look them up", lambda: self.emit(
                "changed", "missing"), True))
        self.__portraits = self.__switch(
            rows, "Pictures of the artists", " ", "artist-pictures").about

        def counted(artists, missing):
            self.__portraits.set_text(
                "%d of %d artists have one. %s" % (
                    artists - missing, artists, self.__gallery.said or
                    "The others are looked for while Canzone is open: "
                    "MusicBrainz is asked with a name and a song or two, the "
                    "pictures come from Wikimedia Commons, %s at most." %
                    size_of(missing)
                    if missing else ""))

        def update(*ignore):
            if self.get_mapped():
                self.__gallery.count(counted)
        self.__gallery.connect("changed", update)
        self.connect("map", update)

        def switched(*ignore):
            App().settings.set_value("artist-pictures-offered",
                                     GLib.Variant("b", True))
            self.__gallery.stop()
            self.__gallery.start()
            update()
        App().settings.connect("changed::artist-pictures", switched)
        self.__switch(rows, "Write them into the music files too",
                      "Then the phone and other players show them as well. "
                      "Off, they are only kept here and no file changes.",
                      "write-names")
        self.__switch(rows, "Use the internet",
                      "For covers and names when you look them up, and for "
                      "photographs if you chose them behind the artwork. "
                      "Never by itself.", "network-access")

    def __make_wall(self):
        rows = self.__section("The wall", "How large the covers hang.")
        self.__slider(rows, "Covers", "", (130, 320, 2),
                      App().settings.get_value("cover-pitch").get_int32(),
                      lambda v: "%d px" % round(v * REST), self.__on_pitch)
        self.__example = Gtk.DrawingArea()
        self.__example.set_size_request(-1, 150)
        self.__example.connect("draw", self.__on_draw_example)
        self.__covers.connect("loaded", lambda *x: self.__example
                              .queue_draw() if self.get_mapped() else None)
        rows.add(self.__example)
        self.__row(rows, "The letters between the covers", "Where the covers "
                   "hang by name, and the months where they hang by date. "
                   "Each is made of the records behind it.")
        box = Gtk.FlowBox(column_spacing=6, row_spacing=6,
                          min_children_per_line=3, max_children_per_line=5,
                          selection_mode=Gtk.SelectionMode.NONE,
                          halign=Gtk.Align.START)
        first = None
        self.__letters = {}
        self.__painter = Painter(self.__covers)
        chosen = App().settings.get_value("wall-letters").get_string()
        for (kind, name) in KINDS:
            button = Gtk.RadioButton.new_from_widget(first)
            button.set_mode(False)
            first = first or button
            button.set_active(kind == chosen)
            button.get_style_context().add_class("letter")
            button.get_accessible().set_name("%s letters" % name)
            part = Gtk.Box.new(Gtk.Orientation.VERTICAL, 6)
            picture = Gtk.Image()
            part.add(picture)
            part.add(Gtk.Label(label=name))
            button.add(part)
            button.connect("toggled", lambda b, k: b.get_active() and
                           App().settings.set_value(
                               "wall-letters", GLib.Variant("s", k)), kind)
            box.add(button)
            button.get_parent().set_can_focus(False)
            self.__letters[kind] = picture
        self.__size_letters()
        rows.add(box)
        self.__choice(rows, "How wide they are", "A thin strip before its "
                      "covers, or a square as large as they are. On shelves "
                      "they are always thin.", ["Thin", "Square"],
                      int(self.__are_square), self.__on_square)
        self.__row(rows, "Behind the covers", "A colour over the whole "
                   "window, or the light of the cover that plays.")
        # As many beside each other as there is room for
        grid = Gtk.FlowBox(column_spacing=10, row_spacing=10, homogeneous=True,
                           min_children_per_line=2, max_children_per_line=4,
                           selection_mode=Gtk.SelectionMode.NONE,
                           halign=Gtk.Align.START)
        first = None
        chosen = App().settings.get_value("wall-ground").get_string()
        for (name, says, colors) in GROUNDS:
            button = Gtk.RadioButton.new_from_widget(first)
            button.set_mode(False)
            first = first or button
            button.set_active(name == chosen)
            button.get_style_context().add_class("letter")
            button.get_accessible().set_name("Behind the covers: %s" % says)
            part = Gtk.Box.new(Gtk.Orientation.VERTICAL, 6)
            swatch = Gtk.DrawingArea()
            swatch.set_size_request(*SWATCH)
            swatch.connect("draw", self.__on_draw_swatch, name)
            part.add(swatch)
            part.add(Gtk.Label(label=says))
            button.add(part)
            button.connect("toggled", self.__on_ground, name)
            grid.add(button)
            button.get_parent().set_can_focus(False)
        rows.add(grid)

    def __make_stage(self):
        rows = self.__section("Only the artwork", "The arrow in the middle "
                              "at the top rolls it down over the wall.")
        self.__choice(rows, "Behind it", "The cover's own light, or a "
                      "photograph of the artist where there is one.",
                      ["The cover", "The artist"],
                      1 if App().settings.get_value("stage-ground")
                      .get_string() == "artist" else 0,
                      lambda i: App().settings.set_value(
                          "stage-ground", GLib.Variant(
                              "s", ("cover", "artist")[i])))

    def __make_sound(self):
        rows = self.__section("Sound", "")
        settings = App().settings

        def flow(seconds):
            on = seconds >= 1
            settings.set_boolean("transitions", on)
            settings.set_boolean("transitions-party-only", False)
            if on:
                settings.set_value("transitions-duration", GLib.Variant(
                    "i", int(seconds) * 1000))
            App().player.update_crossfading()
        flows = settings.get_value("transitions").get_boolean() and\
            not settings.get_value("transitions-party-only").get_boolean()
        self.__slider(rows, "Songs flow into each other",
                      "The next one begins while the last one fades.",
                      (0, 12, 1), settings.get_value(
                          "transitions-duration").get_int32() / 1000
                      if flows else 0,
                      lambda v: "%d s" % v if v >= 1 else "off", flow)

        def even(i):
            settings.set_enum("replay-gain", i)
            for plugin in App().player.plugins:
                plugin.build_audiofilter()
            App().player.reload_track()
        self.__choice(rows, "Even out loudness", "For songs whose files say "
                      "how loud they are (ReplayGain).",
                      ["Off", "By song", "By album"],
                      settings.get_enum("replay-gain"), even)
        self.__row(rows, "Equalizer", "", self.__button(
            "Open", lambda: self.emit("changed", "equalizer")))

    def __make_together(self):
        rows = self.__section(
            "Your other devices", "Stars and playlists, the same on all of "
            "them, through the music folder. It has to be the same folder "
            "everywhere: Syncthing, Nextcloud and the like do that.")
        self.__switch(rows, "Keep them together", "Each device writes one "
                      "small file there, in a hidden folder called "
                      ".canzone, and reads the others'. Nothing goes over "
                      "the internet by itself.", "together")
        self.__agree = self.__button("Bring them together",
                                     self.__together.agree)
        self.__devices = self.__row(rows, "How it stands", " ", self.__agree)

        def update(*ignore):
            on = self.__together.is_on
            self.__devices.set_text(self.__together.said if on and
                                    self.__together.said else
                                    "Looking\u2026" if on else "Off.")
            self.__agree.set_visible(on and bool(self.__together.asks))

        def switched(*ignore):
            if self.__together.is_on:
                # Two ways of agreeing would undo each other
                App().settings.set_value("phone-sync",
                                         GLib.Variant("b", False))
                self.__together.start()
            else:
                self.__together.stop()
            update()
        self.__agree.set_no_show_all(True)
        self.__together.connect("changed", update)
        App().settings.connect("changed::together", switched)
        update()

    def __make_phone(self):
        rows = self.__section(
            "Your phone", "Playlists and stars, the same on both. For an "
            "Android phone on its cable whose player keeps its lists in "
            "the Music folder, as Sony's does.")
        self.__sync = self.__button("Look at the phone", self.__on_sync)
        self.__phone = self.__row(rows, "Playlists and stars", " ",
                                  self.__sync)
        self.__unknown = Gtk.Expander(label="Songs that aren't here")
        self.__unknown.get_style_context().add_class("about")
        self.__unknown.set_no_show_all(True)
        self.__names = Gtk.Label(xalign=0, wrap=True, selectable=True,
                                 wrap_mode=Pango.WrapMode.WORD_CHAR)
        self.__names.show()
        self.__unknown.add(self.__names)
        rows.add(self.__unknown)
        self.__by_itself = self.__switch(
            rows, "Whenever it is plugged in", "By itself, after the first "
            "time.", "phone-sync")

    def __make_line(self):
        rows = self.__section("The line", "What played, what plays and what "
                              "comes, every song as wide as it is long.")
        self.__choice(rows, "Which one moves", "Songs move: the white mark "
                      "stays in the middle with play and pause on it, and the "
                      "songs go by under it. Pull them to choose the moment. "
                      "The buttons at the top go away; a right click on a "
                      "song has the rest.",
                      ["Mark moves", "Songs move"],
                      1 if App().settings.get_value("line-centred")
                      .get_boolean() else 0,
                      lambda n: App().settings.set_boolean("line-centred",
                                                           n == 1))

    def __make_window(self):
        rows = self.__section("The window", "")
        self.__switch(rows, "Show each new song in a corner of the screen",
                      "For a few seconds, while you work in another window, "
                      "with buttons to go back, stop and go on. Nothing of "
                      "it stays in your notifications.",
                      "song-strip")
        self.__switch(rows, "Go on playing when I close it",
                      "The desktop widget and the keyboard still work it.",
                      "background-mode")
        self.__switch(rows, "Start where I left off", "The same song, at "
                      "the same place, with what followed.", "save-state")

    def __make_about(self):
        rows = self.__section(
            "%s %s" % (NAME, VERSION), "Free software: use it, share it, "
            "change it, under the GNU GPL, version 3 or later.")
        self.__row(rows, "Made from Lollypop",
                   "The engine under the wall is Lollypop 1.4.49 by C\u00e9dric "
                   "Bellegarde and others. Covers and names: MusicBrainz and "
                   "the Cover Art Archive. Photographs: Wikimedia Commons.")
        self.__row(rows, "\u00a9 2014\u20132026 C\u00e9dric Bellegarde and others, "
                   "\u00a9 2026 Digital Enchanter",
                   "It comes with no warranty at all. The licence says what "
                   "you may do with it: nearly everything, as long as those "
                   "you give it to may do the same.",
                   self.__button("The licence", lambda: self.emit(
                       "changed", "licence")))
        self.__row(rows, "Its page", "News, the newest version, and its "
                   "source.", self.__button("Open", lambda: self.emit(
                       "changed", "home")))

#######################
# PRIVATE: CHANGES    #
#######################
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

        def line(text, about, tip, done):
            row = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 10)
            row.set_size_request(-1, 44)
            name = Gtk.Label(label=text, xalign=0,
                             ellipsize=Pango.EllipsizeMode.MIDDLE)
            name.get_style_context().add_class("setting")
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
            line(name, "", "Take this folder out of the player. Its files "
                 "stay", (lambda u=uri: keep("music-uris", [
                     x for x in uris if x != u])) if len(uris) > 1 else None)
        for name in left:
            line(name, "not on the wall, but the search finds it",
                 "Show it on the wall again",
                 lambda n=name: keep("left-out-folders", [
                     x for x in left if x != n]))
        buttons = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 10)
        buttons.set_margin_top(10)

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
        buttons.add(self.__button("Add a folder", add_folder))
        buttons.add(self.__button("Leave one off the wall", leave_out))
        self.__folders.add(buttons)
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
        self.__missing.set_text(
            " and ".join(parts) + ". You see what is found before anything "
            "changes. Right-click a cover to look up only that one."
            if parts else "Nothing is missing. Right-click a cover to look "
            "for a better one.")
        return False

    def __on_ground(self, button, name):
        if button.get_active():
            App().settings.set_value("wall-ground", GLib.Variant("s", name))
            self.emit("changed", "ground")

    def __on_draw_swatch(self, widget, cr, name):
        """
            Show a ground small
            @param widget as Gtk.DrawingArea
            @param cr as cairo.Context
            @param name as str => see GROUNDS
        """
        (w, h) = (widget.get_allocated_width(), widget.get_allocated_height())
        colors = colors_of(name, self.color)
        rounded(cr, 0.5, 0.5, w - 1, h - 1, 7)
        cr.clip_preserve()
        if len(colors) == 1:
            cr.set_source_rgb(*(v / 255 for v in colors[0]))
        else:
            slope = cairo.LinearGradient(0, 0, w, h)
            for (i, color) in enumerate(colors):
                slope.add_color_stop_rgb(i / (len(colors) - 1),
                                         *(v / 255 for v in color))
            cr.set_source(slope)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.22)
        cr.set_line_width(2)
        cr.stroke()
        if name == "cover":
            cr.set_source_surface(icon("albums", 26, TEXT,
                                       self.get_scale_factor(),
                                       self.get_window()),
                                  (w - 26) / 2, (h - 26) / 2)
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

    def __on_square(self, i):
        """
            Thin letters, or square ones
            @param i as int
        """
        App().settings.set_value("wall-letters-square",
                                 GLib.Variant("b", i == 1))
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
        for (kind, name) in KINDS:
            if square:
                image = self.__painter.pixbuf(mark, SQUARE * scale, kind)
            else:
                image = self.__painter.pixbuf(
                    mark, LETTER * scale, kind, THIN).new_subpixbuf(
                    0, 0, round(LETTER * THIN * scale), LETTER * scale)
            GLib.idle_add(show, kind, image)

    def __on_pitch(self, value):
        App().settings.set_value("cover-pitch", GLib.Variant("i",
                                                             int(value)))
        self.__example.queue_draw()
        self.emit("changed", "pitch")

    def __on_draw_example(self, widget, cr):
        """
            Show some covers in the size chosen
            @param widget as Gtk.DrawingArea
            @param cr as cairo.Context
        """
        pitch = App().settings.get_value("cover-pitch").get_int32()
        (wide, high) = (widget.get_allocated_width(),
                        widget.get_allocated_height())
        size = pitch * REST
        cr.push_group()
        (x, i) = (0, 0)
        while x < wide and i < len(self.__tiles):
            cover = self.__covers.get(self.__tiles[i].key)
            i += 1
            if cover is None:
                if self.__covers.is_missing(self.__tiles[i - 1].key):
                    continue
                cr.rectangle(x, 0, size, size)
                cr.set_source_rgb(*rgb("#1d2025"))
                cr.fill()
            else:
                cr.save()
                cr.rectangle(x, 0, size, size)
                cr.clip()
                cr.translate(x, 0)
                cr.scale(size / cover.size, size / cover.size)
                cr.set_source_surface(cover.surface, 0, 0)
                cr.get_source().set_filter(cairo.FILTER_GOOD)
                cr.paint()
                cr.restore()
            x += pitch
        # It goes on behind the page
        cr.set_operator(cairo.OPERATOR_DEST_OUT)
        for (start, end) in (((wide - 90, 0), (wide, 0)),
                             ((0, high - 60), (0, high))):
            shade = cairo.LinearGradient(*start, *end)
            shade.add_color_stop_rgba(0, 0, 0, 0, 0)
            shade.add_color_stop_rgba(1, 0, 0, 0, 1)
            cr.set_source(shade)
            cr.paint()
        cr.pop_group_to_source()
        cr.paint()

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
        self.__phone.set_text(link.said or (
            "Last the same %s." % link.last if link.last else
            "Plug it in and have a look first: nothing changes before you "
            "say so."))
        self.__phone.show()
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
        active = App().settings.get_value("phone-sync").get_boolean()
        if self.__by_itself.get_active() != active:
            self.__by_itself.set_active(active)
