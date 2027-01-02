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

import os
from threading import Thread

from gi.repository import GLib, GObject, Gtk

from lollypop.define import App, LOLLYPOP_DATA_PATH, StorageType
from lollypop.logger import Logger
from lollypop.wall_lookup import Lookup, guesses
from lollypop.wall_desk import FOLDER as COVERS, Desk
from lollypop.wall_names import (
    PICTURES, credits, picture_of, put_credit, put_picture, taken_back)
from lollypop.wall_portraits import FOLDER, Portraits
from lollypop.wall_theme import AGENT

"""
    Pictures of the artists: offered once, looked for after a yes, and shared
    with the other devices through the music folder
"""

NOTES = LOLLYPOP_DATA_PATH + "/portraits.json"
# What one weighs on its way here, px wide and MB
WIDE = 960
EACH = 0.3
# Fewer than this aren't worth a question
FEW = 10


class Gallery(GObject.Object):
    """
        Looks after the pictures beside everything else
    """
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # These songs have another cover now
        "covers": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self, library, together, lookup=None):
        """
            Init gallery
            @param library as Library
            @param together as Together
            @param lookup as Lookup/None => for tests
        """
        GObject.Object.__init__(self)
        self.__library = library
        self.__together = together
        self.__lookup = lookup
        self.__at_work = None
        self.__desk = None
        self.__desk_seen = 0
        self.__desk_with = None
        self.said = ""
        GLib.timeout_add_seconds(20, self.__watch)
        # Somebody said yes to a device: what waited comes in at once
        together.connect("changed", lambda x: self.__watch())

    @property
    def is_on(self):
        settings = App().settings
        return settings.get_value("artist-pictures").get_boolean() and\
            settings.get_value("network-access").get_boolean()

    def start(self):
        """
            Share what is here, and look for the others if somebody said yes
        """
        if self.__at_work is not None:
            return
        shelf = self.__together.shelf
        # The folder is there: some device wanted them
        sharing = shelf is not None and (
            self.is_on or os.path.isdir("%s/%s" % (shelf, FOLDER)))
        if not sharing and not self.is_on:
            return
        self.__at_work = Portraits(shelf if sharing else None, NOTES,
                                   App().artist_art.get_path, credits.get)
        Thread(target=self.__work, args=(self.__at_work, self.is_on),
               daemon=True).start()

    def bring_covers(self):
        """
            Covers chosen here and elsewhere come together, and wishes from a
            phone are looked for
        """
        shelf = self.__together.shelf
        devices = self.__together.devices
        if shelf is None or self.__desk is not None:
            return
        # Nothing of a device is used before somebody said yes to it, and
        # a cover in the folder doesn't say which device laid it there:
        # while one waits for its answer, and until the folder was looked
        # at, all of them wait, and ours aren't laid beside them
        if devices is None or self.__together.strangers:
            return
        desk = self.__desk = Desk(
            shelf, self.__together.device, self.__together.songs(),
            lambda uri: picture_of([uri]),
            lambda uri, data: put_picture(uri, data, False), taken_back,
            devices)
        looking = App().settings.get_value("network-access").get_boolean()

        def work():
            try:
                changed = desk.exchange()
                if looking:
                    lookup = self.__lookup or Lookup(AGENT)
                    changed += desk.answer(lambda w: cover_for(lookup, w))
                if changed:
                    GLib.idle_add(self.emit, "covers", changed)
            except Exception as e:
                Logger.error("Gallery::bring_covers(): %s", e)
            self.__desk_seen = age_of(shelf)
            self.__desk_with = devices
            self.__desk = None
        Thread(target=work, daemon=True).start()

    def stop(self):
        """
            Not any more
        """
        if self.__desk is not None:
            self.__desk.stopped = True
        if self.__at_work is not None:
            self.__at_work.stopped = True
            self.__at_work = None

    def count(self, done):
        """
            How many artists there are, and how many have none yet
            @param done as function => (int, int)
        """
        def work():
            artists = self.__library.artists_and_songs()
            missing = Portraits(None, NOTES, App().artist_art.get_path)\
                .missing(artists)
            GLib.idle_add(done, len(artists), missing)
        Thread(target=work, daemon=True).start()

#######################
# PRIVATE             #
#######################
    def __watch(self):
        """
            Something came into the shared folder, or a cover was chosen here
            @return bool
        """
        shelf = self.__together.shelf
        # (a device that belongs now may have wished for something long
        # ago)
        if shelf is not None and self.__desk is None and (
                age_of(shelf) != self.__desk_seen or
                self.__together.devices != self.__desk_with):
            self.bring_covers()
        return True

    def __work(self, portraits, looking):
        """
            Beside the window
            @param portraits as Portraits
            @param looking as bool
        """
        try:
            artists = self.__library.artists_and_songs()
            new = portraits.share([name for (name, songs) in artists])
            Logger.info("Gallery: %d pictures shared", new)
            if looking:
                self.__say("Looking for pictures of the artists\u2026")
                lookup = self.__lookup or Lookup(AGENT)
                got = portraits.fetch(
                    artists, lambda name, songs: lookup.photograph(
                        name, list(dict.fromkeys(
                            guesses(s, name)[0][0] for s in songs)), WIDE),
                    self.__found)
                Logger.info("Gallery: %d pictures found", got)
        except Exception as e:
            Logger.error("Gallery::__work(): %s", e)
        if self.__at_work is portraits:
            self.__at_work = None
            self.__say("")

    def __found(self, name, data, credit):
        """
            One more
            @param name as str
            @param data as bytes
            @param credit as str
        """
        if credit:
            put_credit(name, credit)
        App().artist_art.add(name, data, StorageType.COLLECTION)
        self.__say("The last one: %s." % name)

    def __say(self, text):
        def say():
            self.said = text
            self.emit("changed")
        GLib.idle_add(say)


def age_of(shelf):
    """
        When covers were laid down last, there or here
        @param shelf as str
        @return float
    """
    return sum(os.path.getmtime(p) for p in (
        "%s/%s" % (shelf, COVERS), PICTURES) if os.path.isdir(p))


def cover_for(lookup, wish):
    """
        The cover a phone wished for
        @param lookup as Lookup
        @param wish as {}
        @return bytes/None
    """
    (title, artists, album) = (str(wish.get(k) or "") for k in (
        "title", "artists", "album"))
    if album:
        answers = lookup.album(album, artists)
    else:
        answers = lookup.song(title, artists, float(wish.get("seconds") or 0))
    for answer in [a for a in answers if a.alike > 0.66 and a.cover][:4]:
        picture = lookup.picture(answer.cover)
        if picture is not None:
            return lookup.picture(answer.cover, 1200) or picture
    return None


class Offer(Gtk.Box):
    """
        Says or asks something once, at the lower edge of the wall
    """

    def __init__(self, title, about, no, yes, done):
        """
            Init offer
            @param title as str
            @param about as str
            @param no as str
            @param yes as str
            @param done as function => (bool)
        """
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.HORIZONTAL,
                         spacing=14)
        self.get_style_context().add_class("offer")
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.END)
        self.set_margin_bottom(26)
        words = Gtk.Box.new(Gtk.Orientation.VERTICAL, 3)
        title = Gtk.Label(label=title, xalign=0)
        title.get_style_context().add_class("setting")
        about = Gtk.Label(label=about, xalign=0, wrap=True,
                          max_width_chars=56)
        about.get_style_context().add_class("about")
        words.add(title)
        words.add(about)
        self.add(words)
        for (text, answer) in ((no, False), (yes, True)):
            button = Gtk.Button.new_with_label(text)
            button.set_valign(Gtk.Align.CENTER)
            button.get_style_context().add_class("pill")
            if answer:
                button.get_style_context().add_class("first")
            button.connect("clicked", lambda x, y=answer: done(y))
            self.add(button)


def pictures_offer(missing, done):
    """
        Pictures of the artists are a big download
        @param missing as int => artists without a picture
        @param done as function => (bool)
        @return Offer
    """
    return Offer("Pictures of your artists?",
                 "%d artists have none yet. Canzone can look for them in the "
                 "background, while it is open: MusicBrainz is asked with an "
                 "artist's name and a song or two, and the pictures come from "
                 "Wikimedia Commons, %s at most." % (
                     missing, size_of(missing)),
                 "Not now", "Look for them", done)


def size_of(missing):
    """
        What it may weigh, in words
        @param missing as int
        @return str
    """
    mb = missing * EACH
    return "%d MB" % (round(mb / 10) * 10 if mb > 20 else max(1, round(mb)))
