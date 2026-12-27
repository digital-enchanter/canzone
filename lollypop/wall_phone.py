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

import json
import os
import re
import shlex
import subprocess
from time import strftime, time
from urllib.parse import unquote

from lollypop.wall_lookup import clean

"""
    The playlists of a phone, kept the same as those here. The phone hangs on
    its cable and its playlists are plain .m3u files in its Music folder, as
    Sony's player and others keep them; the songs themselves are the same
    files on both sides, whatever carries them across.
    Nothing here knows the window: the merging can be tried by itself.
"""

FOLDER = "/storage/emulated/0/Music"
STARS = "Stars"     # the playlist that stands for the stars
KEPT = 30           # how many copies of the phone's lists are kept
LOST = "canzone: this list could not be read"


class NoPhone(Exception):
    """
        There is no phone, or it doesn't let us in. Says what to do
    """


class Phone:
    """
        A phone on its cable, through Android's own adb
    """

    def __init__(self, run=None):
        """
            Init phone
            @param run as callable => stands in for adb in tests
        """
        self.__run = run or self.__adb
        self.__serial = None
        # The one it was last time, if several answer
        self.known = None
        self.name = ""

    @property
    def serial(self):
        """
            Which phone it is
            @return str/None
        """
        return self.__serial

    def find(self):
        """
            Look for a phone
            @raise NoPhone
        """
        try:
            lines = self.__run(["devices", "-l"]).decode().splitlines()[1:]
        except FileNotFoundError:
            raise NoPhone("This needs adb, the tool that talks to Android "
                          "phones: the package is called adb.")
        except Exception as e:
            raise NoPhone("The phone doesn't answer: %s" % e)
        found = [line.split() for line in lines if line.strip()]
        # A pretend phone for trying out apps isn't anybody's phone
        ready = [f for f in found if f[1] == "device" and
                 not f[0].startswith("emulator-")]
        if not ready:
            raise NoPhone(
                "The phone asks whether it may trust this computer: say yes "
                "on its screen." if any(f[1] == "unauthorized" for f in found)
                else "Plug your phone in with its cable, with USB debugging "
                "switched on.")
        self.__serial = next((f[0] for f in ready if f[0] == self.known),
                             ready[0][0])
        self.name = self.shell("getprop ro.product.model").strip()

    def shell(self, command):
        """
            Let the phone do something
            @param command as str
            @return str
        """
        return self.__run((["-s", self.__serial] if self.__serial else []) +
                          ["exec-out", command]).decode("utf-8", "replace")

    def read(self):
        """
            Read the phone's playlists
            @return {str: [str]} => name: its lines
        """
        # Not with ls: some phones' ls writes a name's spaces as "\\ "
        names = [os.path.basename(n) for n in self.shell(
            "for f in %s/*.m3u; do [ -f \"$f\" ] && echo \"$f\"; done; true" %
            FOLDER).splitlines()]
        lists = {}
        for name in names:
            text = self.shell("cat %s 2>/dev/null || echo; echo %s" % (
                shlex.quote(FOLDER + "/" + name), shlex.quote(LOST)))
            if not text.rstrip("\n").endswith(LOST):
                # Broken off: not the same as an empty one
                raise OSError("%s could not be read" % name)
            text = text.rstrip("\n")[:-len(LOST)]
            lists[name[:-4]] = [line.rstrip("\r") for line in
                                text.lstrip("\ufeff").split("\n")
                                if line.strip()]
        return lists

    def write(self, name, lines):
        """
            Write a playlist. The file itself stays, only what is in it
            changes, so that it goes on belonging to the phone's player
            @param name as str
            @param lines as [str]
        """
        path = FOLDER + "/" + name + ".m3u"
        text = "\n".join(lines) + "\n"
        old = self.shell("cat %s 2>/dev/null; true" % shlex.quote(path))
        self.__run((["-s", self.__serial] if self.__serial else []) +
                   ["shell", "cat > %s" % shlex.quote(path)],
                   text.encode("utf-8"))
        back = self.shell("cat %s" % shlex.quote(path))
        if back != text:
            if old:
                self.__run((["-s", self.__serial] if self.__serial else []) +
                           ["shell", "cat > %s" % shlex.quote(path)],
                           old.encode("utf-8"))
            raise OSError("%s didn't arrive whole" % name)
        # Its library should know at once
        self.shell("content call --uri content://media --method scan_file "
                   "--arg %s" % shlex.quote(path))

    def has(self, paths):
        """
            Which of these files are on the phone
            @param paths as [str] => as the playlists write them
            @return set
        """
        there = set()
        for i in range(0, len(paths), 60):
            part = paths[i:i + 60]
            answer = self.shell("cd %s && for f in %s; do [ -f \"$f\" ] && "
                                "echo y || echo n; done; true" % (
                                    FOLDER, " ".join(shlex.quote(p)
                                                     for p in part)))
            there.update(p for (p, a) in zip(part, answer.split())
                         if a == "y")
        return there

    def card(self, songs):
        """
            Where the songs lie on the phone: on its card, or inside
            @param songs as [str] => some of them, from the Music folder on
            @return str => "" or the way to the card, as the lists write it
        """
        tried = songs[:12]
        best = ("", 0)
        cards = [d for d in self.shell("ls -1 /storage").split()
                 if re.fullmatch("[0-9A-F]{4}-[0-9A-F]{4}", d)]
        for (way, root) in [("", FOLDER + "/")] + [
                ("../../../%s/Music/" % c, "/storage/%s/Music/" % c)
                for c in cards]:
            there = self.shell("for f in %s; do [ -f \"$f\" ] && echo y; "
                               "done; true" % " ".join(
                                   shlex.quote(root + s) for s in tried))
            if there.count("y") > best[1]:
                best = (way, there.count("y"))
        return best[0]

    def __adb(self, args, data=None):
        """
            Run adb
            @param args as [str]
            @param data as bytes => for its input
            @return bytes
        """
        done = subprocess.run(["adb"] + args, input=data or b"",
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=30)
        if done.returncode != 0:
            raise OSError(done.stderr.decode("utf-8", "replace").strip() or
                          "adb failed")
        return done.stdout


class Songs:
    """
        Finds the song a playlist means, also when its file was moved or
        renamed since
    """

    def __init__(self, uris, roots):
        """
            Init songs
            @param uris as [str] => every song here
            @param roots as [str] => the music folders, as uris
        """
        self.__roots = [root.rstrip("/") + "/" for root in roots]
        self.__uris = set(uris)
        self.__paths = {}
        self.__names = {}
        self.__words = {}
        for uri in uris:
            path = self.path(uri)
            if path is None:
                continue
            self.__paths[path] = uri
            name = os.path.basename(path)
            self.__names.setdefault(name.lower(), []).append(uri)
            self.__words.setdefault(words(name), []).append(uri)

    def path(self, uri):
        """
            A song's place in the music folder
            @param uri as str
            @return str/None
        """
        for root in self.__roots:
            if uri.startswith(root):
                return unquote(uri[len(root):])
        return None

    def uri(self, line):
        """
            Which song a line of a playlist means
            @param line as str
            @return str/None
        """
        if line in self.__uris:
            return line
        if line.startswith("file://"):
            line = unquote(line[7:])
        path = line.split("/Music/", 1)[1] if "/Music/" in line else line
        if path in self.__paths:
            return self.__paths[path]
        name = os.path.basename(path)
        for found in (self.__names.get(name.lower()),
                      self.__words.get(words(name)) if words(name)
                      else None):
            if found and (len(found) == 1 or are_copies(found)):
                return sorted(found, key=len)[0]
        # "01 Intro.mp3" is on many records: better none than another song
        return None


def are_copies(uris):
    """
        True if these files are one and the same song
        @param uris as [str]
        @return bool
    """
    try:
        return len({os.path.getsize(unquote(u[7:])) for u in uris}) == 1
    except OSError:
        return False


def words(name):
    """
        The words of a file's name, whatever their order and whatever a
        downloader added
        @param name as str
        @return frozenset
    """
    name = re.sub(r"^\d{1,3}[-. ]+(\d{1,2}[-. ]+)?(?=\D)", "", name)
    name = re.sub(r"^\w+\.(app|io|com) - ", "", name, flags=re.I)
    name = clean(re.sub(r"\.\w{2,4}$", "", name))
    name = re.sub(r"\b(feat|ft|featuring|vs|and)\b", " ", name, flags=re.I)
    return frozenset(re.findall(r"\w+", name.lower()))


def merge(base, here, there):
    """
        One list out of two that were the same once: what either side added
        is added, what either side took away goes
        @param base as [str]/None => as both were last time
        @param here as [str]
        @param there as [str]
        @return [str] => in the phone's order, then what is new from here
    """
    gone_here = set(base or []) - set(here)
    gone_there = set(base or []) - set(there)
    result = [u for u in there if u not in gone_here]
    known = set(there)
    result += [u for u in here if u not in known and u not in gone_there]
    return result


class Sync:
    """
        Brings the lists here and there together
    """

    def __init__(self, phone, folder):
        """
            Init sync
            @param phone as Phone
            @param folder as str => where to remember, and to keep copies
        """
        self.__phone = phone
        self.__file = folder + "/phone.json"
        self.__copies = folder + "/phone-lists"
        self.__state = {"base": {}, "gone": [], "last": 0}
        try:
            with open(self.__file) as f:
                self.__state.update(json.load(f))
        except (OSError, ValueError):
            pass
        phone.known = self.__state.get("serial")

    @property
    def last(self):
        """
            When both were last brought together
            @return int => seconds since 1970, 0 for never
        """
        return self.__state["last"]

    def run(self, here, songs):
        """
            Read the phone and find out what has to change on both sides
            @param here as {str: [str]} => the lists here: name: uris
            @param songs as Songs
            @return Changes
        """
        there = self.__phone.read()
        changes = Changes()
        # What another phone doesn't have, nobody took away
        changes.first = not self.last or\
            self.__state.get("serial") != self.__phone.serial
        base = {} if changes.first else self.__state["base"]
        # Files were renamed since: what a list means stays the same
        was = here
        here = {name: [songs.uri(u) or u for u in uris]
                for (name, uris) in here.items()}
        base = {name: [songs.uri(u) or u for u in uris]
                for (name, uris) in base.items()}
        way = None
        for name in sorted(set(here) | set(there)):
            if name in base and (name not in here or name not in there) and\
                    name != STARS:
                # Someone put this list away on one side. It isn't brought
                # back, and it isn't deleted on the other side either
                changes.gone.append(name)
                continue
            if name in self.__state["gone"] and not (
                    name in here and name in there):
                changes.gone.append(name)
                continue
            lines = there.get(name, [])
            meant = [None if line.startswith("#") else songs.uri(line)
                     for line in lines]
            uris = [u for u in meant if u is not None]
            merged = merge(base.get(name), here.get(name, []), uris)
            whole = list(dict.fromkeys(merged))
            changes.unknown[name] = [
                line for (line, u) in zip(lines, meant)
                if u is None and not line.startswith("#")]
            changes.taken += len(set(here.get(name, [])) - set(whole))
            if here.get(name) and not whole:
                # Hardly anybody's wish: a phone that is still locked shows
                # no lists at all
                changes.emptied.append(name)
            if whole != was.get(name) and (whole or name in was):
                changes.here[name] = whole
            # The phone's lines as they are, with the right way to each song
            wanted = set(merged)
            if way is None and (merged or uris):
                way = self.__phone.card([songs.path(u) for u in
                                         (uris or merged)
                                         if songs.path(u)][:12])
            # A song that isn't on the phone stays off its list: it goes on
            # it by itself the day it gets there
            known = set(uris)
            fresh = {way + songs.path(u): u for u in merged
                     if u not in known and songs.path(u)} if way is not None\
                else {}
            there_too = self.__phone.has(list(fresh)) if fresh else set()
            late = {u for (p, u) in fresh.items() if p not in there_too}
            merged = [u for u in merged if u not in late]
            changes.late += len(late)
            new = []
            for (line, u) in zip(lines, meant):
                if u is None:
                    new.append(line)
                elif u in wanted:
                    new.append((way or "") + songs.path(u)
                               if songs.path(u) else line)
            new += [way + songs.path(u) for u in merged
                    if u not in known and songs.path(u)]
            if not new or not new[0].startswith("#EXTM3U"):
                new.insert(0, "#EXTM3U")
            if new != lines and (len(new) > 1 or lines):
                changes.there[name] = new
            changes.base[name] = merged
            changes.mended += sum(
                1 for (line, u) in zip(lines, meant) if u is not None and
                u in wanted and line != (way or "") + (songs.path(u) or ""))
        changes.before = {name: there[name] for name in changes.there
                          if name in there}
        return changes

    def write(self, changes):
        """
            Bring the phone's lists up to date. As they were, they are kept
            @param changes as Changes
        """
        if changes.before:
            copy = "%s/%s" % (self.__copies, strftime("%Y-%m-%d %H.%M.%S"))
            os.makedirs(copy, exist_ok=True)
            for (name, lines) in changes.before.items():
                with open("%s/%s.m3u" % (copy, name), "w") as f:
                    f.write("\n".join(lines) + "\n")
            self.__forget_old()
        for (name, lines) in changes.there.items():
            self.__phone.write(name, lines)

    def done(self, changes):
        """
            Remember how both sides are now
            @param changes as Changes
        """
        self.__state = {"base": changes.base, "gone": changes.gone,
                        "last": int(time()), "serial": self.__phone.serial}
        with open(self.__file + ".new", "w") as f:
            json.dump(self.__state, f, ensure_ascii=False, indent=1)
        os.replace(self.__file + ".new", self.__file)

    def __forget_old(self):
        """
            Keep the newest copies of the phone's lists only
        """
        for old in sorted(os.listdir(self.__copies))[:-KEPT]:
            folder = os.path.join(self.__copies, old)
            for name in os.listdir(folder):
                os.unlink(os.path.join(folder, name))
            os.rmdir(folder)


class Changes:
    """
        What has to change on both sides
    """

    def __init__(self):
        """
            Init changes
        """
        # This phone was never here before, or it is another one
        self.first = False
        # Songs and stars that would go from here
        self.taken = 0
        self.emptied = []     # lists that would have nothing left
        self.here = {}        # name: the whole list, as uris
        self.there = {}       # name: the whole file, as lines
        self.before = {}      # name: that file as it was
        self.base = {}        # name: what both sides have then
        self.unknown = {}     # name: lines that mean no song here
        self.gone = []        # lists put away on one side
        self.mended = 0       # lines whose song was moved or renamed
        self.late = 0         # songs that aren't on the phone yet

    @property
    def lost(self):
        """
            How many songs on the phone's lists aren't here
            @return int
        """
        return sum(len(lines) for lines in self.unknown.values())
