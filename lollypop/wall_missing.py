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
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango

from threading import Thread

from lollypop import wall_into, wall_names
from lollypop.define import App
from lollypop.logger import Logger
from lollypop.sqlcursor import SqlCursor
from lollypop.wall_giving import FORM, Handover, page, together
from lollypop.wall_lookup import Lookup, Unanswered
from lollypop.wall_theme import AGENT, TEXT, TEXT2, disc, ms, rgb, write

SIDE = 176        # a found cover
HIGH = 266        # with what is written below it
AT_ONCE = 4       # songs in one question


class Proposal:
    """
        What was found for something on the wall, to be taken or left
    """

    def __init__(self, kind, tile, rows, found, picture):
        """
            Init proposal
            @param kind as str => "cover" or "names": what was wanting
            @param tile as Tile
            @param rows as [Row]
            @param found as Found
            @param picture as bytes/None
        """
        self.kind = kind
        self.tile = tile
        self.rows = rows
        self.found = found
        self.picture = picture
        self.is_ticked = found.is_sure

    @property
    def names(self):
        """
            The names it brings; an album with several songs keeps its own
            @return {}
        """
        if len(self.rows) != 1 or not self.found.name:
            return {}
        values = {"name": self.found.name,
                  "artists": ";".join(self.found.artists)}
        if self.found.album:
            values["album"] = self.found.album
        for key in ("year", "number"):
            if getattr(self.found, key):
                values[key] = getattr(self.found, key)
        return values


class Search(GObject.Object):
    """
        Goes through what is wanting, beside the window's own work, and goes
        on when one looks at something else
    """
    __gsignals__ = {
        "found": (GObject.SignalFlags.RUN_FIRST, None,
                  (GObject.TYPE_PYOBJECT,)),
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, library):
        """
            Init search
            @param library as Library
        """
        GObject.Object.__init__(self)
        self.__library = library
        self.lookup = Lookup(AGENT)
        self.proposals = []
        self.asked = 0
        self.total = 0
        self.failed = 0
        # Which run it is: what an older one still finds is not wanted
        self.__number = 0
        self.__is_running = False

    @property
    def is_running(self):
        """
            True while it looks
            @return bool
        """
        return self.__is_running

    def start(self, wanting):
        """
            Look for everything that is wanting
            @param wanting as [(str, Tile, [Row])]
        """
        self.stop()
        (self.proposals, self.asked, self.failed) = ([], 0, 0)
        self.total = len(wanting)
        self.__is_running = True
        Thread(target=self.__work, args=(list(wanting), self.__number),
               daemon=True).start()
        self.emit("changed")

    def stop(self):
        """
            Look no further
        """
        self.__number += 1
        self.__is_running = False
        self.emit("changed")

    def one(self, tile, rows, done):
        """
            Everything that could be meant by one picture
            @param tile as Tile
            @param rows as [Row]
            @param done as callable => ([Proposal]/None)
        """
        def work():
            try:
                if len(rows) == 1:
                    answers = self.lookup.song(
                        rows[0].name, rows[0].artists,
                        rows[0].duration / 1000, 12)
                else:
                    answers = self.lookup.album(tile.name, tile.artists, 12)
                result = [Proposal("names", tile, rows, a,
                                   self.lookup.picture(a.cover)
                                   if a.cover else None) for a in answers]
            except Unanswered:
                result = None
            except Exception as e:
                # An answer that isn't what was expected: the page says so,
                # and doesn't go on asking for ever
                Logger.warning("Search::one(): %s", e)
                result = None
            GLib.idle_add(done, result)
        Thread(target=work, daemon=True).start()

#######################
# PRIVATE             #
#######################
    def __work(self, wanting, number):
        """
            Ask about one after the other
            @param wanting as [(str, Tile, [Row])]
            @param number as int
        """
        songs = [w for w in wanting if len(w[2]) == 1]
        others = [w for w in wanting if len(w[2]) > 1]
        groups = [songs[i:i + AT_ONCE] for i in range(0, len(songs),
                                                      AT_ONCE)]
        groups = [[w] for w in others] + groups
        tries = {}
        while groups and self.__number == number:
            group = groups.pop(0)
            try:
                if len(group[0][2]) > 1:
                    results = [self.lookup.album(group[0][1].name,
                                                 group[0][1].artists)]
                else:
                    results = self.lookup.songs([
                        (rows[0].name, rows[0].artists,
                         rows[0].duration / 1000)
                        for (kind, tile, rows) in group])
            except Unanswered:
                # Its servers are busy: later once more
                tries[id(group)] = tries.get(id(group), 0) + 1
                if tries[id(group)] < 3:
                    groups.append(group)
                else:
                    self.failed += len(group)
                continue
            except Exception as e:
                Logger.warning("Search::__work(): %s", e)
                self.failed += len(group)
                continue
            for ((kind, tile, rows), answers) in zip(group, results):
                proposal = self.__choose(kind, tile, rows, answers)
                if proposal is not None and self.__number == number:
                    GLib.idle_add(self.__deliver, proposal, number)
            self.asked += len(group)
            GLib.idle_add(self.emit, "changed")
        GLib.idle_add(self.__finish, number)

    def __finish(self, number):
        if self.__number == number:
            self.__is_running = False
            self.emit("changed")
        return False

    def __choose(self, kind, tile, rows, answers):
        """
            The answer to propose, if any is worth it
            @param kind as str
            @param tile as Tile
            @param rows as [Row]
            @param answers as [Found]
            @return Proposal/None
        """
        answers = [a for a in answers if a.alike > 0.66]
        for answer in answers[:4]:
            picture = self.lookup.picture(answer.cover)\
                if answer.cover else None
            if picture is not None:
                return Proposal(kind, tile, rows, answer, picture)
        if answers and kind == "names" and answers[0].album:
            return Proposal(kind, tile, rows, answers[0], None)
        return None

    def __deliver(self, proposal, number):
        if self.__number == number:
            self.proposals.append(proposal)
            self.emit("found", proposal)
        return False


class Card(Gtk.DrawingArea):
    """
        A proposal to look at. A click takes it or leaves it
    """
    __gsignals__ = {
        "chosen": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, proposal, covers, ticks=True):
        """
            Init card
            @param proposal as Proposal
            @param covers as Covers
            @param ticks as bool => several can be taken
        """
        Gtk.DrawingArea.__init__(self)
        self.proposal = proposal
        self.__covers = covers
        self.__ticks = ticks
        self.__is_hot = False
        self.__surface = None
        self.set_size_request(SIDE, HIGH)
        self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK |
                        Gdk.EventMask.BUTTON_PRESS_MASK |
                        Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.connect("draw", self.__on_draw)
        self.connect("enter-notify-event", self.__on_cross, True)
        self.connect("leave-notify-event", self.__on_cross, False)
        self.connect("button-press-event", lambda *x: True)
        self.connect("button-release-event", self.__on_release)
        if proposal.picture is None:
            number = covers.connect("loaded", self.__on_loaded)
            self.connect("destroy", lambda x: covers.disconnect(number))
        self.show()

    def __on_loaded(self, covers, key):
        if key == self.proposal.tile.key:
            self.queue_draw()

    def __on_cross(self, widget, event, is_hot):
        self.__is_hot = is_hot
        self.get_window().set_cursor(Gdk.Cursor.new_from_name(
            self.get_display(), "pointer"))
        self.queue_draw()

    def __on_release(self, widget, event):
        if event.button == 1:
            self.proposal.is_ticked = not self.proposal.is_ticked
            self.queue_draw()
            self.emit("chosen")
        return True

    def __picture(self):
        """
            The cover found, or the one there is
            @return (cairo.Surface, float)/None
        """
        if self.proposal.picture is None:
            cover = self.__covers.get(self.proposal.tile.key)
            return (cover.surface, cover.size) if cover else None
        if self.__surface is None:
            try:
                scale = self.get_scale_factor()
                stream = Gio.MemoryInputStream.new_from_bytes(
                    GLib.Bytes.new(self.proposal.picture))
                pixbuf = GdkPixbuf.Pixbuf.new_from_stream_at_scale(
                    stream, SIDE * scale, SIDE * scale, False, None)
                self.__surface = Gdk.cairo_surface_create_from_pixbuf(
                    pixbuf, scale, self.get_window())
            except GLib.Error as e:
                Logger.warning("Card::__picture(): %s", e)
                self.proposal.picture = None
                return None
        return (self.__surface, SIDE)

    def __on_draw(self, widget, cr):
        """
            Draw the card
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        proposal = self.proposal
        (found, on) = (proposal.found, proposal.is_ticked or
                       not self.__ticks)
        alpha = 1 if on or self.__is_hot else 0.5
        cr.rectangle(0, 0, SIDE, SIDE)
        cr.set_source_rgb(*rgb("#1d2025"))
        cr.fill()
        picture = self.__picture()
        if picture is not None:
            cr.save()
            cr.scale(SIDE / picture[1], SIDE / picture[1])
            cr.set_source_surface(picture[0], 0, 0)
            cr.get_source().set_filter(cairo.FILTER_GOOD)
            cr.paint_with_alpha(alpha)
            cr.restore()
        else:
            write(self, cr, "Only names, no cover", 14, SIDE - 30, SIDE - 28,
                  13, TEXT2)
        if self.__is_hot:
            cr.rectangle(1, 1, SIDE - 2, SIDE - 2)
            cr.set_source_rgba(1, 1, 1, 0.9)
            cr.set_line_width(2)
            cr.stroke()
        if self.__ticks:
            disc(cr, 24, 24, 15, 1)
            cr.arc(24, 24, 12, 0, 6.3)
            cr.set_source_rgba(1, 1, 1, 1 if proposal.is_ticked else 0.6)
            cr.set_line_width(1.6)
            (cr.fill_preserve if proposal.is_ticked else cr.stroke)()
            if proposal.is_ticked:
                cr.new_path()
                cr.set_source_rgb(*rgb("#111316"))
                cr.set_line_width(2.2)
                cr.move_to(18.5, 24.5)
                cr.line_to(22.5, 28.5)
                cr.line_to(30, 20)
                cr.stroke()
        name = found.name or found.album
        y = SIDE + 9
        write(self, cr, name, 0, y, SIDE, 14, TEXT, True, alpha)
        write(self, cr, ", ".join(found.artists), 0, y + 20, SIDE, 13,
              TEXT2, False, alpha)
        about = ", ".join(str(v) for v in (
            found.album if found.name else found.kind, found.year) if v)
        write(self, cr, about, 0, y + 38, SIDE, 13, TEXT2, False, alpha)
        now = proposal.rows[0].name if len(proposal.rows) == 1 else\
            proposal.tile.name
        if now != name:
            write(self, cr, "now: " + now, 0, y + 58, SIDE, 12, "#7d838d",
                  False, alpha)


class MissingPage(Gtk.ScrolledWindow):
    """
        What was found for the wall's empty places, to be looked through
    """
    __gsignals__ = {
        # These songs have other names or covers now
        "renewed": (GObject.SignalFlags.RUN_FIRST, None,
                    (GObject.TYPE_PYOBJECT,)),
        "back": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # Where it is switched on
        "internet": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, library, covers, search):
        """
            Init page
            @param library as Library
            @param covers as Covers
            @param search as Search
        """
        Gtk.ScrolledWindow.__init__(self)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.__library = library
        self.__covers = covers
        self.search = search
        self.__single = None
        self.__undo = None
        # What could be added to the encyclopaedia, and who shows its form
        self.__record = None
        self.__handover = None
        self.browse = lambda address: Gtk.show_uri_on_window(
            self.get_toplevel(), address, Gdk.CURRENT_TIME)
        box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        box.set_margin_start(28)
        box.set_margin_end(28)
        box.set_margin_top(10)
        box.set_margin_bottom(40)
        top = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 12)
        words = Gtk.Box.new(Gtk.Orientation.VERTICAL, 5)
        self.__title = Gtk.Label(xalign=0)
        self.__title.get_style_context().add_class("title1")
        self.__about = Gtk.Label(xalign=0, wrap=True, max_width_chars=90)
        self.__about.get_style_context().add_class("about")
        words.add(self.__title)
        words.add(self.__about)
        top.pack_start(words, True, True, 0)
        self.__take = Gtk.Button()
        self.__take.get_style_context().add_class("first")
        self.__take.connect("clicked", lambda x: self.__on_take())
        self.__other = Gtk.Button()
        self.__other.connect("clicked", self.__on_other)
        for button in (self.__other, self.__take):
            button.get_style_context().add_class("pill")
            button.set_valign(Gtk.Align.START)
            top.pack_start(button, False, False, 0)
        box.add(top)
        # Below the words, so that it doesn't come where "Back" was a moment
        # ago: a record to add, and all that their form is given
        self.__offer = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        self.__give = Gtk.Button(label="Add it at MusicBrainz",
                                 halign=Gtk.Align.START, margin_top=20)
        self.__give.get_style_context().add_class("pill")
        self.__give.get_style_context().add_class("first")
        self.__give.connect("clicked", self.__on_give)
        self.__given = Gtk.Grid(column_spacing=14, row_spacing=8,
                                margin_top=32, halign=Gtk.Align.START)
        self.__offer.add(self.__give)
        self.__offer.add(self.__given)
        self.__offer.show_all()
        self.__offer.set_no_show_all(True)
        self.__offer.hide()
        box.add(self.__offer)
        self.__cards = Gtk.FlowBox(
            homogeneous=True, column_spacing=22, row_spacing=24,
            min_children_per_line=3, max_children_per_line=40,
            selection_mode=Gtk.SelectionMode.NONE, margin_top=30,
            halign=Gtk.Align.START, valign=Gtk.Align.START)
        box.add(self.__cards)
        self.add(box)
        self.show_all()
        search.connect("found", self.__on_found)
        search.connect("changed", lambda x: self.__update())

    def show_all_wanting(self):
        """
            Look for everything, or go on looking
        """
        self.__single = None
        self.__offer.hide()
        self.__fill(self.search.proposals)
        if not self.search.is_running and not self.search.proposals:
            self.__title.set_text("Covers and names")
            if self.__is_off():
                return
            self.__about.set_text("Looking through your music for what is "
                                  "missing\u2026")

            def count():
                SqlCursor.add(App().db)
                try:
                    wanting = self.__library.wanting()
                finally:
                    SqlCursor.remove(App().db)
                GLib.idle_add(self.search.start, wanting)
            Thread(target=count, daemon=True).start()
        self.__update()

    def __is_off(self):
        """
            Say so if the internet is switched off in the preferences
            @return bool
        """
        if App().settings.get_value("network-access"):
            return False
        self.__about.set_text("The internet is switched off in the "
                              "preferences, so nobody can be asked.")
        self.__take.hide()
        self.__offer.hide()
        self.__set_other("Go to the switch")
        return True

    def show_one(self, tile, rows):
        """
            Everything that could be meant by one picture
            @param tile as Tile
            @param rows as [Row]
        """
        self.__single = (tile, rows)
        self.__fill([])
        name = rows[0].name if len(rows) == 1 else tile.name
        self.__title.set_text(name)
        self.__about.set_text("Asking MusicBrainz\u2026")
        self.__take.hide()
        self.__offer.hide()
        self.__set_other("")
        if self.__is_off():
            return

        def done(proposals):
            if self.__single is None or self.__single[0] is not tile:
                return False
            if proposals is None:
                self.__about.set_text("MusicBrainz is too busy to answer "
                                      "right now. Try again in a while.")
            elif not proposals:
                self.__tell_unknown(tile, rows)
            else:
                self.__about.set_text("Click the one it is. Nothing changes "
                                      "until you do.")
            self.__fill(proposals or [])
            return False
        self.search.one(tile, rows, done)

    @property
    def cards(self):
        """
            What is shown
            @return [Card]
        """
        return [child.get_child() for child in self.__cards.get_children()]

    def take(self, proposals):
        """
            Hang the covers and use the names
            @param proposals as [Proposal]
        """
        into_files = App().settings.get_value("write-names")
        self.__take.set_sensitive(False)
        self.__about.set_text("Fetching the covers in full size\u2026")

        def work():
            (names, pictures, failed) = ({}, {}, 0)
            for p in proposals:
                try:
                    values = p.names
                    data = None
                    if p.picture is not None:
                        data = self.search.lookup.picture(p.found.cover, 1200)\
                            or p.picture
                        for row in p.rows[:1]:
                            pictures[row.uri] = data
                    if values:
                        names[p.rows[0].uri] = values
                    if into_files:
                        for row in p.rows:
                            if wall_into.ending.is_set():
                                # The program ends: the file in work is
                                # finished, no other is begun
                                return
                            try:
                                wall_names.write_into_file(
                                    row.uri, values or {}, data)
                            except Exception as e:
                                failed += 1
                                Logger.error("MissingPage::take(): %s: %s",
                                             row.uri, e)
                except Exception as e:
                    # Whatever goes wrong with one, the others are taken and
                    # the button works again
                    failed += 1
                    Logger.error("MissingPage::take(): %s", e)
            GLib.idle_add(done, names, pictures, failed)

        def done(names, pictures, failed):
            before = (wall_names.put(names), {
                uri: wall_names.put_picture(uri, data)
                for (uri, data) in pictures.items()})
            self.__undo = None if into_files else (before, proposals)
            for p in proposals:
                if p in self.search.proposals:
                    self.search.proposals.remove(p)
            self.__take.set_sensitive(True)
            self.__said = "%s taken.%s" % (
                many(len(proposals), "One is", "%d are"),
                " %d files couldn't be written." % failed if failed else "")
            self.emit("renewed", proposals)
            if self.__single is not None:
                self.emit("back")
            else:
                self.__fill(self.search.proposals)
                self.__update()
            return False
        Thread(target=work, daemon=True).start()

    __said = ""

    def undo(self):
        """
            Put back what was taken last
        """
        if self.__undo is None:
            return
        ((names, pictures), proposals) = self.__undo
        self.__undo = None
        wall_names.put(names)
        for (uri, data) in pictures.items():
            wall_names.put_picture(uri, data)
        self.__said = "It is as it was."
        self.search.proposals += proposals
        self.emit("renewed", proposals)
        self.__fill(self.search.proposals)
        self.__update()

#######################
# PRIVATE             #
#######################
    def __tell_unknown(self, tile, rows):
        """
            Nobody knows it there. If it is a whole record, and not one song
            from somewhere, whoever has it can add it
            @param tile as Tile
            @param rows as [Row]
        """
        record = self.__library.record_for(tile, rows)
        if record is None or not record.is_known_enough:
            self.__about.set_text(
                "MusicBrainz doesn't know it. Edits, mash-ups and videos "
                "are seldom in there.")
            return
        self.__record = record
        self.__about.set_text(
            "MusicBrainz, the free music encyclopaedia, knows no record of "
            "this name. You can add it there, for everybody: their form opens "
            "in your browser, filled in with what you see here. You check it "
            "and send it, with a free account of theirs.%s" % (
                " By the numbers, some of its songs are missing here: those "
                "you add by hand." if record.is_missing_some else ""))
        self.__show_given(record)
        self.__offer.show()

    def __show_given(self, record):
        """
            What their form is given
            @param record as Record
        """
        for child in self.__given.get_children():
            child.destroy()

        def put(text, column, row, wide=1, is_quiet=False, x=0, guests=""):
            label = Gtk.Label(label=text, xalign=x,
                              ellipsize=Pango.EllipsizeMode.END)
            if guests:
                label.set_markup('%s   <span foreground="%s">%s</span>' % (
                    GLib.markup_escape_text(text), TEXT2,
                    GLib.markup_escape_text(guests)))
            if column == 2:
                label.set_max_width_chars(72)
            if is_quiet:
                label.get_style_context().add_class("about")
            self.__given.attach(label, column, row, wide, 1)
        put("Record", 0, 0, 1, True)
        put(record.name, 1, 0, 3)
        put("Artist", 0, 1, 1, True)
        put(record.whose, 1, 1, 3)
        put("Songs", 0, 2, 1, True)
        row = 2
        for (n, songs) in enumerate(record.discs):
            if len(record.discs) > 1:
                put("Disc %d" % (n + 1), 1, row, 3, True)
                row += 1
            for (number, song) in zip(record.numbers(songs), songs):
                put(str(number), 1, row, 1, True, 1)
                put(song.name, 2, row, guests=together(record.guests(song)))
                if song.length:
                    put(ms(song.length), 3, row, 1, True, 1)
                row += 1
        self.__given.show_all()

    def __on_give(self, button):
        """
            Open their form, filled in
        """
        if self.__is_off():
            return
        if self.__handover is not None:
            self.__handover.close()
        try:
            self.__handover = Handover(page(self.__record))
            address = self.__handover.address
        except OSError as e:
            # Then at least the empty one
            Logger.error("MissingPage::__on_give(): %s", e)
            (self.__handover, address) = (None, FORM)
        try:
            self.browse(address)
        except GLib.Error as e:
            Logger.error("MissingPage::__on_give(): %s", e)
            self.__about.set_text("No browser could be opened.")
            return
        self.__about.set_text(
            "Their form is opening in your browser. Nothing is added until "
            "you send it there. Once it is in, it is found here like any "
            "other record.")

    def __fill(self, proposals):
        """
            Show cards
            @param proposals as [Proposal]
        """
        for child in self.__cards.get_children():
            child.destroy()
        for proposal in proposals:
            self.__add(proposal)

    def __add(self, proposal):
        card = Card(proposal, self.__covers, self.__single is None)
        card.connect("chosen", self.__on_chosen)
        self.__cards.add(card)
        self.__cards.show_all()

    def __update(self):
        """
            Say how far it is
        """
        if self.__single is not None:
            return
        search = self.search
        count = len(search.proposals)
        ticked = len([p for p in search.proposals if p.is_ticked])
        self.__title.set_text("Covers and names")
        if search.is_running:
            text = "Asking MusicBrainz, the free music encyclopaedia: %d of "\
                "%d so far, %s found. You can go and listen; it carries on."\
                % (search.asked, search.total, count or "none")
        elif search.total:
            text = "Asked about %d. %s known there. Those with a tick are "\
                "sure; look at the others before you take them." % (
                    search.total, many(count, "One is", "%d are"))
            if search.failed:
                text += " About %d nobody answered." % search.failed
        else:
            text = "Nothing is missing."
        self.__about.set_text((self.__said + " " if self.__said else "") +
                              text)
        self.__take.set_visible(ticked > 0)
        self.__take.set_label("Take the one ticked" if ticked == 1 else
                              "Take the %d ticked" % ticked)
        self.__set_other("Stop" if search.is_running else
                         "Undo" if self.__undo is not None else "")

    def __set_other(self, label):
        """
            What else can be done here. The way back isn't that: it stands
            at the top left, as on every page
            @param label as str => may be empty
        """
        self.__other.set_label(label)
        self.__other.set_visible(bool(label))

    def __on_found(self, search, proposal):
        if self.__single is None and self.get_mapped():
            self.__add(proposal)
        self.__update()

    def __on_chosen(self, card):
        if self.__single is not None:
            self.take([card.proposal])
        else:
            self.__update()

    def __on_take(self):
        self.take([p for p in self.search.proposals if p.is_ticked])

    def __on_other(self, button):
        if button.get_label() == "Go to the switch":
            self.emit("internet")
        elif self.__single is None and self.search.is_running:
            self.search.stop()
        elif self.__single is None and self.__undo is not None:
            self.undo()


def many(count, one, more):
    return one if count == 1 else more % count
