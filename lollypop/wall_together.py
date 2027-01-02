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
from json import dump, dumps, load
from time import strftime, time
from urllib.parse import quote, unquote

from gi.repository import Gio, GLib, GObject

from lollypop import wall_sync as sync
from lollypop.define import App, LOLLYPOP_DATA_PATH, LovedFlags
from lollypop.logger import Logger
from lollypop.sqlcursor import SqlCursor
from lollypop.wall_names import names as right_names

"""
    Stars, playlists and right names, the same on all of somebody's devices,
    through the music folder these share. The rules are in wall_sync.py; here
    they meet the library. The library is the truth, the file only its copy.
"""

FOLDER = ".canzone"
MANY = 20                 # so much a merge may take away without asking
SOON_MS = 5000            # after a change here
SELDOM = 600              # s, for what changed only elsewhere, and for plays


class Shelf:
    """
        The hidden folder all devices share. Each writes its own files only
    """

    def __init__(self, path, device):
        """
            Init shelf
            @param path as str
            @param device as str => our id
        """
        self.path = path
        self.__device = device
        self.__good = {}

    def read(self):
        """
            Read what lies there. A file that can't be read stands for what
            was read from it last, never for nothing
            @return ({str: {}}, [str]) => what each says, names of newer ones
        """
        (found, newer) = ({}, [])
        for name in sorted(os.listdir(self.path)
                           if os.path.isdir(self.path) else ()):
            if not sync.OURS.match(name):
                continue
            try:
                with open("%s/%s" % (self.path, name),
                          encoding="utf-8") as f:
                    view = sync.read(f.read())
            except sync.Newer:
                newer.append(name)
                continue
            except (OSError, UnicodeDecodeError):
                view = None
            if view is not None:
                self.__good[name] = view
            if name in self.__good:
                found[name] = self.__good[name]
        return (found, newer)

    def write(self, text, plays=False):
        """
            Write our file, whole or not at all
            @param text as str
            @param plays as bool => the one that counts plays
        """
        os.makedirs(self.path, exist_ok=True)
        name = "%s/%s%s.json" % (self.path, self.__device,
                                 ".plays" if plays else "")
        put(name, text)
        if not plays:
            # What was in a copy of ours made in a conflict is in it now
            for other in os.listdir(self.path):
                if other.startswith(self.__device + ".sync-conflict-"):
                    os.remove("%s/%s" % (self.path, other))


def put(name, text):
    """
        Write a file so that nobody ever sees half of it
        @param name as str
        @param text as str
    """
    with open(name + "~", "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(name + "~", name)


class Together(GObject.Object):
    """
        Keeps the library and the shared folder in step
    """
    __gsignals__ = {
        # Something else to say about it
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # Stars or lists are others now
        "renewed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        # Something was played on another device
        "played": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, library, shelf=None, kept=None):
        """
            Init together
            @param library as Library
            @param shelf as str/None => the shared folder, for tests
            @param kept as str/None => our own notes, for tests
        """
        GObject.Object.__init__(self)
        self.__library = library
        self.__folder = None
        self.__shelf_path = shelf
        self.__kept = kept or LOLLYPOP_DATA_PATH + "/together.json"
        self.__state = self.__load()
        self.__shelf = None
        self.__written = None
        self.__plays_written = 0
        self.__timeout_id = None
        self.__monitor = None
        self.__others = {}
        self.__belonging = None
        # Asked before others come in for the first time, and before a merge
        # that takes much away
        self.strangers = []
        self.asks = ""
        self.said = ""

    @property
    def is_on(self):
        """
            True if it is switched on in the preferences
            @return bool
        """
        return App().settings.get_value("together").get_boolean()

    @property
    def device(self):
        """
            Our id
            @return str
        """
        return self.__state["id"]

    @property
    def shelf(self):
        """
            The folder all devices share, None if they don't
            @return str/None
        """
        return self.__shelf.path if self.__shelf is not None else None

    @property
    def devices(self):
        """
            The other devices in the folder that belong to us: somebody
            said yes to them, here or on one of them
            @return {str}/None => their ids; None as long as nobody has
                                  looked into the folder
        """
        return self.__belonging

    def songs(self):
        """
            The songs in the shared music folder
            @return {str: str} => path from the music folder on: uri
        """
        if self.__folder is None:
            return {}
        return {path: song[0] for (path, song) in
                Here(self.__library, self.__folder).songs.items()}

    def start(self):
        """
            Begin, or begin again after it was switched on
        """
        if not self.is_on:
            return
        self.__folder = self.__music()
        if self.__folder is None:
            self.__say("No music folder that could be shared.")
            return
        self.__shelf = Shelf(self.__shelf_path or "%s/%s" % (
            self.__folder, FOLDER), self.device)
        try:
            os.makedirs(self.__shelf.path, exist_ok=True)
        except OSError as e:
            self.__say("It can't write into %s: %s." % (
                self.__folder, e.strerror))
            self.__shelf = None
            return
        self.__monitor = Gio.File.new_for_path(self.__shelf.path)\
            .monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.__monitor.connect("changed", self.__on_shelf_changed)
        self.soon(1500)

    def stop(self):
        """
            Our file stays: it is a copy of the stars at least
        """
        if self.__timeout_id is not None:
            GLib.source_remove(self.__timeout_id)
            self.__timeout_id = None
            self.bring()
        if self.__monitor is not None:
            self.__monitor.cancel()
            self.__monitor = None
        self.__shelf = None
        self.__belonging = None
        self.__count({}, None)

    def soon(self, wait=SOON_MS):
        """
            Something changed: look after it in a moment
            @param wait as int => ms
        """
        if self.__shelf is None or self.__timeout_id is not None:
            return
        self.__timeout_id = GLib.timeout_add(wait, self.__on_time)

    def agree(self):
        """
            The answer to a question was yes: these are my devices, or: do
            it, however much it takes away
        """
        if self.strangers:
            for view in self.strangers:
                self.__state["sets"] = sorted(
                    set(self.__state["sets"]) | set(view.get("sets", [])))
            self.__keep_copy("before the first time")
            self.strangers = []
            self.bring()
        elif self.asks:
            self.__keep_copy("before much was taken away")
            self.bring(True)

    def bring(self, whatever=False):
        """
            What changed here goes into what we know, what others changed
            comes here, and our file says what we know then
            @param whatever as bool => however much it takes away
            @return bool => True if something changed here
        """
        if self.__shelf is None:
            return False
        begun = time()
        state = self.__state
        here = Here(self.__library, self.__folder)
        (found, newer) = self.__shelf.read()
        ours = {n: v for (n, v) in found.items() if n[:10] == self.device}
        first = not state["sets"]
        mine = set(state["sets"])
        (known, self.strangers, belonging) = ([], [], set())
        for (name, view) in found.items():
            if ".plays" in name or name[:10] == self.device:
                continue
            if mine & set(view.get("sets", [])):
                known.append(view)
                belonging.add(name[:10])
                mine |= set(view.get("sets", []))
            else:
                self.strangers.append(view)
        self.__belonging = belonging
        if first:
            state["sets"] = sorted(mine) or [sync.new_id()]
        state["clock"] = max(state["clock"], sync.clock_of(
            known + [v for (n, v) in ours.items() if ".plays" not in n]))
        # A copy of our own file counts as well: one put back from a backup,
        # or made in a conflict
        view = sync.merge([state["view"]] + [
            v for (n, v) in ours.items() if ".plays" not in n])
        state["view"] = view
        self.__take_in(here, first)
        merged = sync.merge([view] + known)
        merged = self.__find_renamed(merged, here)
        wants = Wants(merged, here, state)
        if wants.taken > MANY and not whatever:
            self.asks = "Another device took away %d stars or songs from "\
                "lists. Do the same here?" % wants.taken
            self.__save()
            self.__say(self.asks)
            return False
        self.asks = ""
        changed = wants.apply(self.__library)
        state["view"] = merged
        if wants.lists:
            state["lists"].update(wants.numbers)
        after = Here(self.__library, here.folder) if changed else here
        state["stars"] = sorted(after.stars)
        state["albums"] = sorted(after.albums)
        state["songs"] = {i: after.lists[n][1] for (i, n) in
                          state["lists"].items() if n in after.lists}
        state["titles"] = {i: after.lists[n][0] for (i, n) in
                           state["lists"].items() if n in after.lists}
        self.__add_hints(merged, after)
        self.__save()
        self.__count(sync.plays_of([
            (n[:10], v) for (n, v) in found.items() if ".plays" in n and
            n[:10] != self.device and
            set(state["sets"]) & set(v.get("sets", []))]), after)
        written = self.__write(after)
        self.__others = {v["device"].get("id", n[:10]): v["device"].get(
            "name", "") for (n, v) in found.items()
            if ".plays" not in n and isinstance(v.get("device"), dict) and
            n[:10] != self.device}
        if not written:
            # That was said already, and nothing else matters as much
            pass
        elif self.strangers:
            self.asks = "%s and its stars and lists are in this folder. "\
                "Bring them together with yours?" % " and ".join(sorted(
                    v.get("device", {}).get("name", "") or "Another device"
                    for v in self.strangers))
            self.__say(self.asks)
        elif newer:
            self.__say("One of your devices has a newer Canzone. Bring this "
                       "one up to date, so that they understand each other.")
        elif self.__others:
            self.__say("The same on this computer and %s. Last looked at "
                       "%s." % (" and ".join(sorted(
                           n or "another" for n in self.__others.values())),
                           strftime("%H:%M")))
        else:
            self.__say("Ready. It waits for another device in %s." %
                       self.__shelf.path)
        Logger.info("Together::bring(): %.0f ms, %s", (time() - begun) * 1000,
                    wants)
        if changed:
            self.emit("renewed")
        return changed

#######################
# PRIVATE             #
#######################
    def __music(self):
        for uri in App().settings.get_music_uris():
            path = Gio.File.new_for_uri(uri).get_path()
            if path and os.path.isdir(path):
                return path.rstrip("/")
        return None

    def __load(self):
        """
            Read our own notes
            @return {}
        """
        state = {"id": sync.new_id(), "sets": [], "clock": 0,
                 "view": sync.empty(), "lists": {}, "stars": [],
                 "albums": [], "songs": {}, "titles": {}, "names": {}}
        try:
            if os.path.exists(self.__kept):
                with open(self.__kept, encoding="utf-8") as f:
                    state.update(load(f))
        except (OSError, ValueError) as e:
            Logger.error("Together::__load(): %s", e)
        return state

    def __save(self):
        put(self.__kept, dumps(self.__state, ensure_ascii=False))

    def __keep_copy(self, why):
        """
            Stars and lists as they are now, so that they can be brought back
            @param why as str
        """
        here = Here(self.__library, self.__folder)
        folder = LOLLYPOP_DATA_PATH + "/kept"
        os.makedirs(folder, exist_ok=True)
        with open("%s/%s %s.json" % (folder, strftime("%Y-%m-%d %H%M%S"),
                                     why), "w", encoding="utf-8") as f:
            dump({"stars": here.stars, "albums": here.albums, "lists": {
                name: songs for (name, songs) in here.lists.values()}}, f,
                ensure_ascii=False, indent=1)

    def __stamp(self):
        self.__state["clock"] = sync.stamp(int(time() * 1000),
                                           self.__state["clock"])
        return self.__state["clock"]

    def __take_in(self, here, first):
        """
            What was changed here since the last time
            @param here as Here
            @param first as bool => all of it was before there were others
        """
        (state, view, by) = (self.__state, self.__state["view"], self.device)
        for (part, now) in (("stars", here.stars), ("albums", here.albums)):
            before = set(state[part])
            known = here.known(view, part)
            changes = [(song, 1) for song in now if song not in before] +\
                [(song, 0) for song in before
                 if song not in now and song in here.songs]
            for (song, on) in changes:
                (key, entry) = known.get(song, (song, None))
                if entry is not None and bool(entry.get("on")) == bool(on):
                    continue
                view[part][key] = dict(entry or {}, by=by, on=on,
                                       at=now.get(song, 0) or int(time()),
                                       t=sync.TAKEN_IN if first
                                       else self.__stamp())
        for (uri, values) in right_names.items():
            song = here.path(uri)
            if song is None or state["names"].get(song) == values:
                continue
            (key, entry) = here.known(view, "names").get(song, (song, None))
            if entry is None or entry.get("v") != values:
                view["names"][key] = {"t": sync.TAKEN_IN if first
                                      else self.__stamp(), "by": by,
                                      "v": dict(values)}
            state["names"][song] = dict(values)
        numbers = {n: i for (i, n) in state["lists"].items()}
        for (number, (name, songs)) in here.lists.items():
            i = numbers.get(number)
            if i is None:
                i = sync.id_of(name) if first else sync.new_id()
                state["lists"][i] = number
            t = sync.TAKEN_IN if first else None
            one = view["lists"].get(i)
            if one is None or sync.is_gone(one) and i not in state["songs"]:
                t = t or self.__stamp()
                one = view["lists"][i] = one or {
                    "gone": {"t": 0, "by": "", "v": 0}, "items": {}}
                one["name"] = {"t": t, "by": by, "v": name}
            elif state["titles"].get(i, name) != name:
                one["name"] = {"t": t or self.__stamp(), "by": by, "v": name}
            if state["songs"].get(i) != songs:
                find = here.finder(view)
                sync.change_list(view, one, songs, t or self.__stamp(), by,
                                 find)
        for (number, i) in numbers.items():
            if number not in here.lists and i in view["lists"] and\
                    not sync.is_gone(view["lists"][i]):
                view["lists"][i]["gone"] = {"t": self.__stamp(), "by": by,
                                            "v": 1}
                del state["lists"][i]
                state["songs"].pop(i, None)

    def __find_renamed(self, view, here):
        """
            Songs that were renamed while nobody looked: said once, for all
            @param view as {}
            @param here as Here
            @return {}
        """
        for part in ("stars", "albums"):
            for (key, entry) in sync.current(view, part).items():
                if not entry.get("on") or here.files.find(key) is not None:
                    continue
                song = here.find_sized(key, view["hints"].get(key))
                if song is not None:
                    view["moved"][key] = {"t": self.__stamp(),
                                          "by": self.device, "to": song}
                    if song in view["moved"]:
                        view["moved"][song] = {"t": self.__stamp(),
                                               "by": self.device, "to": song}
        return view

    def __add_hints(self, view, here):
        """
            By what others can recognize a song that has another name there
            @param view as {}
            @param here as Here
        """
        keys = [k for part in ("stars", "albums") for (k, e) in
                sync.current(view, part).items() if e.get("on")] + [
            song for one in view["lists"].values()
            for (i, song) in sync.songs_of(view, one)]
        for key in keys:
            if key not in view["hints"]:
                song = here.files.find(key)
                if song is not None:
                    view["hints"][key] = here.hint(song)

    def __count(self, plays, here):
        """
            Tell the library what was played on the other devices. Ours are
            in it already, and our own file never says anything but ours
            @param plays as {str: (int, int)} => by their place in the folder
            @param here as Here/None => None: nobody shares any more
        """
        elsewhere = {}
        for (key, (count, last)) in plays.items():
            song = here.files.find(key)
            if song is not None and count > 0:
                uri = here.songs[song][0]
                elsewhere[uri] = elsewhere.get(uri, 0) + count
        if elsewhere != self.__library.elsewhere:
            self.__library.elsewhere = elsewhere
            self.emit("played")

    def __write(self, here):
        """
            Our file, if it says something else now, and how often songs were
            played here, once in a while
            @param here as Here
            @return bool => False if it can't be written
        """
        state = self.__state
        head = {"canzone": sync.FORMAT, "sets": state["sets"],
                "device": {"id": self.device, "name": GLib.get_host_name(),
                           "app": "linux"}}
        said = sync.said(dict(state["view"], sets=state["sets"]))
        try:
            if said != self.__written:
                self.__shelf.write(sync.said(dict(
                    state["view"], clock=state["clock"], **head)).decode(
                        "utf-8", "surrogatepass"))
                self.__written = said
            if time() - self.__plays_written > SELDOM:
                self.__plays_written = time()
                self.__shelf.write(dumps(dict(head, plays=here.plays()),
                                         ensure_ascii=False,
                                         separators=(",", ":")), True)
        except (OSError, UnicodeEncodeError) as e:
            Logger.error("Together::__write(): %s", e)
            self.__say("It can't write into %s: %s" % (self.__shelf.path, e))
            return False
        return True

    def __say(self, text):
        self.said = text
        self.emit("changed")

    def __on_time(self):
        self.__timeout_id = None
        try:
            self.bring()
        except Exception as e:
            Logger.error("Together::bring(): %s", e)
            self.__say("That didn't work: %s" % e)
        return False

    def __on_shelf_changed(self, monitor, f, other, event):
        names = [g.get_basename() for g in (f, other) if g is not None]
        if any(sync.OURS.match(n) and not n.startswith(self.device)
               for n in names):
            self.soon(2000)


class Here:
    """
        The library as the others know it: songs by their place in the music
        folder
    """

    def __init__(self, library, folder):
        """
            Read it
            @param library as Library
            @param folder as str
        """
        self.folder = folder
        self.__start = "file://" + quote(folder) + "/"
        # path => (uri, ms, title)
        self.songs = {}
        (self.stars, self.albums, self.lists) = ({}, {}, {})
        self.__plays = {}
        given = library.star_times()
        with SqlCursor(App().db) as sql:
            rows = sql.execute(
                "SELECT tracks.rowid, tracks.uri, tracks.duration,\
                        tracks.name, tracks.loved, tracks.popularity,\
                        tracks.ltime, tracks.album_id, albums.loved,\
                        albums.name FROM tracks, albums\
                 WHERE albums.rowid=tracks.album_id AND tracks.uri LIKE\
                 'file:%' ORDER BY tracks.album_id, tracks.discnumber,\
                 tracks.tracknumber, tracks.uri").fetchall()
        each = {}
        for row in rows:
            each[row[7]] = each.get(row[7], 0) + 1
        seen = set()
        for (i, uri, long, name, loved, count, last, album, album_loved,
             album_name) in rows:
            song = self.path(uri)
            if song is None:
                continue
            self.songs[song] = (uri, long or 0, name)
            if (loved or 0) & LovedFlags.LOVED:
                self.stars[song] = given.get("t%s" % i, 0)
            if count:
                self.__plays[song] = [int(count), int(last or 0)]
            # An album's star hangs on its first song
            if album not in seen:
                seen.add(album)
                if (album_loved or 0) & LovedFlags.LOVED and\
                        album_name != "Unknown" and each[album] > 1:
                    self.albums[song] = given.get("a%s" % album, 0)
        self.files = sync.Files({s: (0, v[1]) for (s, v) in
                                 self.songs.items()})
        self.__sized = None
        playlists = App().playlists
        for (number, name) in playlists.get():
            if playlists.get_smart(number):
                continue
            songs = [self.path(u) for u in playlists.get_track_uris(number)]
            self.lists[number] = (name, [s for s in songs if s is not None
                                         and s in self.songs])

    def path(self, uri):
        """
            A song's place in the music folder
            @param uri as str
            @return str/None => None outside of it, or if it isn't text
        """
        if not uri.startswith("file://"):
            return None
        path = unquote(uri[7:], errors="surrogateescape")
        if not path.startswith(self.folder + "/"):
            return None
        path = path[len(self.folder) + 1:]
        try:
            path.encode("utf-8")
        except UnicodeEncodeError:
            return None
        return path

    def plays(self):
        """
            How often songs were played here, and when last
            @return {str: [int, int]}
        """
        return self.__plays

    def hint(self, song):
        """
            By what a song can be recognized
            @param song as str
            @return [int, int, str] => bytes, ms, title
        """
        (uri, long, name) = self.songs[song]
        try:
            size = os.path.getsize("%s/%s" % (self.folder, song))
        except OSError:
            size = 0
        return [size, long, name or ""]

    def find_sized(self, key, hint):
        """
            Find a renamed song by its size
            @param key as str
            @param hint as []/None
            @return str/None
        """
        if not hint:
            return None
        if self.__sized is None:
            self.__sized = sync.Files({s: tuple(self.hint(s)[:2])
                                       for s in self.songs})
        return self.__sized.find(key, hint)

    def known(self, view, part):
        """
            What is known about the songs that are here
            @param view as {}
            @param part as str
            @return {str: (str, {})} => song: the name it is kept under, entry
        """
        result = {}
        for (key, entry) in sync.current(view, part).items():
            song = self.files.find(key)
            if song is None:
                continue
            had = result.get(song)
            if had is None or sync.later(had[1], entry) is entry:
                result[song] = (key, entry)
        return result

    def finder(self, view):
        """
            To find a list's songs here
            @param view as {}
            @return callable => (str) => str/None
        """
        return self.files.find


class Wants:
    """
        What has to change here so that it is as all agree
    """

    def __init__(self, view, here, state):
        """
            Compare
            @param view as {}
            @param here as Here
            @param state as {}
        """
        self.__here = here
        self.on = {}
        self.off = []
        self.albums = {}
        self.taken = 0
        for (song, (key, entry)) in here.known(view, "stars").items():
            if entry.get("on") and song not in here.stars:
                self.on[song] = entry.get("at", 0)
            elif not entry.get("on") and song in here.stars:
                self.off.append(song)
        for (song, (key, entry)) in here.known(view, "albums").items():
            if bool(entry.get("on")) != (song in here.albums):
                self.albums[song] = (bool(entry.get("on")),
                                     entry.get("at", 0))
        self.taken = len(self.off) + sum(
            1 for (on, at) in self.albums.values() if not on)
        # list id => (number here or None, name, songs or None if it goes)
        self.lists = {}
        self.numbers = {}
        for (i, one) in view["lists"].items():
            number = state["lists"].get(i)
            (name, songs) = here.lists.get(number, (None, None))
            if sync.is_gone(one):
                if songs is not None:
                    self.lists[i] = (number, name, None)
                    self.taken += len(songs)
                continue
            wanted = [here.files.find(s) for (n, s) in
                      sync.songs_of(view, one)]
            wanted = [s for s in wanted if s is not None]
            if wanted != songs or one["name"]["v"] != name:
                self.lists[i] = (number if songs is not None else None,
                                 one["name"]["v"], wanted)
                if songs is not None:
                    self.taken += max(0, len(songs) - len(wanted))

    def __str__(self):
        return "%d stars come, %d go, %d albums, %d lists" % (
            len(self.on), len(self.off), len(self.albums), len(self.lists))

    def apply(self, library):
        """
            Do it
            @param library as Library
            @return bool => True if there was something to do
        """
        uri = lambda song: self.__here.songs[song][0]
        if self.on or self.off or self.albums:
            library.take_stars(
                {uri(s): at for (s, at) in self.on.items()},
                [uri(s) for s in self.off],
                {uri(s): v for (s, v) in self.albums.items()})
        playlists = App().playlists
        for (i, (number, name, songs)) in self.lists.items():
            if songs is None:
                playlists.remove(number)
                continue
            if number is None:
                number = self.numbers[i] = playlists.add(name)
            elif playlists.get_name(number) != name:
                playlists.rename(number, name)
            with SqlCursor(playlists, True) as sql:
                sql.execute("DELETE FROM tracks WHERE playlist_id=?",
                            (number,))
                sql.executemany("INSERT INTO tracks VALUES (?, ?)",
                                [(number, uri(s)) for s in songs])
        return bool(self.on or self.off or self.albums or self.lists)
