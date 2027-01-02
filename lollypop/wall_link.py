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

from gi.repository import GLib, GObject

from json import dump
from os import makedirs
from threading import Thread
from time import strftime

from lollypop.define import App, LOLLYPOP_DATA_PATH
from lollypop.logger import Logger
from lollypop.sqlcursor import SqlCursor
from lollypop.wall_line import clock
from lollypop.wall_phone import STARS, NoPhone, Phone, Songs, Sync

FEW = 5           # so much may go from here without a question


class Link(GObject.Object):
    """
        The library's side of the phone: which lists and stars there are, and
        what to do with what comes back. The first time it asks before
        anything is written; after that it does it when the phone is there
    """
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # Lists or stars are others now
        "renewed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, library, phone=None):
        """
            Init link
            @param library as Library
            @param phone as Phone => another one in tests
        """
        GObject.Object.__init__(self)
        self.__library = library
        self.__phone = phone or Phone()
        self.__sync = Sync(self.__phone, LOLLYPOP_DATA_PATH)
        self.__is_busy = False
        self.changes = None
        self.said = ""
        self.unknown = {}
        self.__watch()

    @property
    def is_busy(self):
        """
            True while it talks to the phone
            @return bool
        """
        return self.__is_busy

    @property
    def last(self):
        """
            When both sides were last the same
            @return str => "" for never
        """
        return clock(self.__sync.last) if self.__sync.last else ""

    def look(self, by_itself=False):
        """
            Read the phone. The first time it only says what would change
            @param by_itself as bool => then a phone that isn't there is no
                                        news
        """
        if self.__is_busy:
            return
        self.__is_busy = True
        self.changes = None
        self.said = "" if by_itself else "Reading the phone\u2026"
        self.emit("changed")
        here = {name: App().playlists.get_track_uris(i)
                for (i, name) in App().playlists.get()
                if not App().playlists.get_smart(i)}
        here[STARS] = self.__library.starred_uris()
        songs = Songs(self.__library.all_uris(),
                      App().settings.get_music_uris())

        def work():
            (changes, error) = (None, "")
            try:
                self.__phone.find()
                changes = self.__sync.run(here, songs)
            except NoPhone as e:
                error = "" if by_itself else str(e)
            except Exception as e:
                Logger.error("Link::look(): %s", e)
                error = "The phone stopped answering: %s" % e
            GLib.idle_add(self.__looked, changes, error)
        Thread(target=work, daemon=True).start()

    def bring_together(self):
        """
            Do what look() found
        """
        changes = self.changes
        if changes is None or self.__is_busy:
            return
        self.__is_busy = True
        self.said = "Bringing the lists together\u2026"
        self.emit("changed")
        self.__apply_here(changes)

        def work():
            error = ""
            try:
                self.__sync.write(changes)
                self.__sync.done(changes)
            except Exception as e:
                Logger.error("Link::bring_together(): %s", e)
                error = "The phone stopped answering: %s" % e
            GLib.idle_add(self.__brought, changes, error)
        Thread(target=work, daemon=True).start()

#######################
# PRIVATE             #
#######################
    def __looked(self, changes, error):
        """
            The phone was read
            @param changes as Changes/None
            @param error as str
        """
        self.__is_busy = False
        if changes is None:
            self.said = error or self.said
        else:
            self.unknown = {k: v for (k, v) in changes.unknown.items() if v}
            if not changes.here and not changes.there:
                Thread(target=self.__sync.done, args=(changes,),
                       daemon=True).start()
                self.said = "Both are the same."
            else:
                self.changes = changes
                much = changes.taken > FEW or changes.emptied
                if not changes.first and not much:
                    self.bring_together()
                    return False
                self.said = self.__tell(changes)
                if much:
                    self.said = "%d songs or stars would go from here, "\
                        "because the phone's lists don't have them any "\
                        "more. %s" % (changes.taken, self.said)
        self.emit("changed")
        return False

    def __tell(self, changes):
        """
            What the first time would change, in plain words
            @param changes as Changes
            @return str
        """
        lists = [name for name in changes.base if name != STARS]
        coming = [name for name in changes.here if name != STARS]
        text = "Your %s has %s. " % (self.__phone.name, "one playlist"
                                     if len(lists) == 1 else
                                     "%d playlists" % len(lists))
        if coming:
            text += "They come here: %s. " % ", ".join(coming)
        if changes.mended:
            text += "On the phone, %d songs in them are led to where they "\
                "lie now, so they play there again. " % changes.mended
        if STARS in changes.there:
            text += "A playlist called %s goes to the phone with your %d "\
                "starred songs: add a song to it there, and it gets its "\
                "star here. " % (STARS, len(changes.base[STARS]))
        return text + "The phone's lists as they are now are kept here, "\
            "and no list is ever deleted."

    def __apply_here(self, changes):
        """
            Bring lists and stars here up to date
            @param changes as Changes
        """
        playlists = App().playlists
        if changes.here:
            self.__keep_copy()
        numbers = {name: i for (i, name) in playlists.get()}
        for (name, uris) in changes.here.items():
            if name == STARS:
                self.__library.set_starred_uris(uris)
                continue
            number = numbers.get(name)
            if number is None:
                number = playlists.add(name)
            with SqlCursor(playlists, True) as sql:
                sql.execute("DELETE FROM tracks WHERE playlist_id=?",
                            (number,))
                for uri in uris:
                    sql.execute("INSERT INTO tracks VALUES (?, ?)",
                                (number, uri))

    def __keep_copy(self):
        """
            Stars and lists here as they are before a phone changes them
        """
        folder = LOLLYPOP_DATA_PATH + "/kept"
        makedirs(folder, exist_ok=True)
        with open("%s/%s before the phone.json" % (
                folder, strftime("%Y-%m-%d %H%M%S")), "w") as f:
            dump({"stars": self.__library.starred_uris(), "lists": {
                name: App().playlists.get_track_uris(i)
                for (i, name) in App().playlists.get()
                if not App().playlists.get_smart(i)}}, f,
                ensure_ascii=False, indent=1)

    def __brought(self, changes, error):
        """
            Both sides are written
            @param changes as Changes
            @param error as str
        """
        self.__is_busy = False
        self.changes = None
        lists = len([name for name in changes.base if name != STARS])
        self.said = error or "%s and %d stars are the same on both. %s" % (
            "One playlist" if lists == 1 else "%d playlists" % lists,
            len(changes.base.get(STARS, [])),
            "%d songs on the phone's lists aren't on this computer."
            % changes.lost if changes.lost else "")
        if not error and not App().settings.get_value("together"):
            # From now on whenever it is plugged in. Not beside the music
            # folder's way: two ways of agreeing would undo each other
            App().settings.set_boolean("phone-sync", True)
        self.emit("renewed")
        self.emit("changed")
        return False

    def __watch(self):
        """
            Notice when a phone is plugged in
        """
        def plugged_in(*ignore):
            self.__soon_id = None
            if App().settings.get_value("phone-sync") and self.__sync.last:
                self.look(True)
            return False

        def on_event(client, action, device):
            if action in ("add", "bind") and self.__soon_id is None:
                # It takes a moment until it can be talked to
                self.__soon_id = GLib.timeout_add_seconds(6, plugged_in)
        self.__soon_id = GLib.timeout_add_seconds(12, plugged_in)
        try:
            import gi
            gi.require_version("GUdev", "1.0")
            from gi.repository import GUdev
            self.__udev = GUdev.Client.new(["usb/usb_device"])
            self.__udev.connect("uevent", on_event)
        except (ImportError, ValueError) as e:
            Logger.info("Link::__watch(): no GUdev: %s", e)
