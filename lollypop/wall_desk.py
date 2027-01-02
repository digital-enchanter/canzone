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
from hashlib import sha1
from time import time

"""
    Covers somebody chose, the same on all devices: they lie in the shared
    folder, each under the name of a song it belongs to. And wishes: a phone
    may not go online, so it writes down which cover it would like, and a
    computer looks for it. Nothing here needs a window
"""

FOLDER = "covers"
WISHES = re.compile(r"^wishes-[a-z0-9]{10}\.json$")
GONE = re.compile(r"^gone-[a-z0-9]{10}\.json$")


def key_of(path):
    """
        The name of a song's cover: the phone finds the same one
        @param path as str => from the music folder on
        @return str
    """
    return sha1(path.encode("utf-8", "surrogatepass")).hexdigest()[:20]


class Desk:
    """
        One look at the shared covers
    """

    def __init__(self, shelf, device, songs, chosen, put, gone=dict,
                 devices=None):
        """
            Init desk
            @param shelf as str => the shared hidden folder
            @param device as str => our id
            @param songs as {str: str} => path from the music folder: uri
            @param chosen as function => (uri): the file of the cover chosen
                   for it here, or None
            @param put as function => (uri, bytes/None): choose this one
                   here, or none
            @param gone as function => (): {str: [int, str]}, uris whose
                   covers were taken back here by hand: when, and which
                   picture it was
            @param devices as {str}/None => the other devices that belong
                   to us. Only their word that a cover was taken back
                   counts, and only their wishes are looked for; None:
                   whoever wrote one
        """
        self.__gone = gone
        self.__devices = devices
        self.__own_gone = "%s/gone-%s.json" % (self.__at(shelf), device)
        self.__folder = self.__at(shelf)
        self.__answers = "%s/answers-%s.json" % (self.__folder, device)
        self.__songs = songs
        self.__chosen = chosen
        self.__put = put
        self.stopped = False

    @staticmethod
    def __at(shelf):
        return "%s/%s" % (shelf, FOLDER)

    def __taken_back(self):
        """
            Which covers were taken away again on any device. Without that
            word the other devices would bring them back
            @return {str: [(int, str)]} => path: when, and which picture
        """
        paths = {uri: path for (path, uri) in self.__songs.items()}
        ours = {paths[uri]: at for (uri, at) in self.__gone().items()
                if uri in paths}
        # Also when the last word was taken back here, by choosing the
        # same picture once more: left lying there, it would take that
        # picture from the others as often as it is laid down
        if self.__songs and load(self.__own_gone) != ours:
            self.__write(os.path.basename(self.__own_gone), json.dumps(
                ours, ensure_ascii=False).encode("utf-8", "surrogatepass"))
        everywhere = {}
        for (path, word) in ours.items():
            self.__hear(everywhere, path, word)
        if os.path.isdir(self.__folder):
            for name in os.listdir(self.__folder):
                if GONE.match(name) and name != os.path.basename(
                        self.__own_gone) and self.__belongs(name[5:15]):
                    for (path, word) in load("%s/%s" % (self.__folder,
                                                        name)).items():
                        self.__hear(everywhere, path, word)
        return everywhere

    @staticmethod
    def __hear(everywhere, path, word):
        """
            Take in one word that a cover was taken back, ours or another
            device's, if it is one
            @param everywhere as {str: [(int, str)]}
            @param path as str
            @param word as [int, str]/int
        """
        if isinstance(word, (int, float)):
            # From before they named the picture
            word = (word, None)
        if isinstance(word, (list, tuple)) and len(word) == 2 and\
                isinstance(word[0], (int, float)):
            everywhere.setdefault(path, []).append(tuple(word))

    def exchange(self):
        """
            What others chose comes here, what was chosen here goes there;
            the later choice counts
            @return [str] => uris that hang differently now
        """
        changed = []
        gone = self.__taken_back()
        there = {}
        if os.path.isdir(self.__folder):
            for name in os.listdir(self.__folder):
                if name.endswith(".jpg") and len(name) == 24:
                    there[name[:20]] = "%s/%s" % (self.__folder, name)
        for (path, uri) in self.__songs.items():
            theirs = there.get(key_of(path))
            ours = self.__chosen(uri)
            words = gone.get(path, ())
            if words and ours is not None and is_gone(ours, words):
                self.__put(uri, None)
                changed.append(uri)
                ours = None
            if words and theirs is not None and is_gone(theirs, words):
                os.unlink(theirs)
                theirs = None
            if theirs is None and ours is None:
                continue
            if theirs is not None and (ours is None or os.path.getmtime(
                    theirs) > os.path.getmtime(ours) + 2):
                data = read(theirs)
                if data and data != (read(ours) if ours else None):
                    chosen = os.path.getmtime(theirs)
                    self.__put(uri, data)
                    changed.append(uri)
                    # It was chosen then, not now: else it would win over
                    # what is chosen there a minute later
                    here = self.__chosen(uri)
                    if here is not None:
                        os.utime(here, (chosen, chosen))
            elif theirs is None or os.path.getmtime(
                    ours) > os.path.getmtime(theirs) + 2:
                data = read(ours)
                if data and data != (read(theirs) if theirs else None):
                    chosen = os.path.getmtime(ours)
                    self.__write(key_of(path) + ".jpg", data)
                    # As old as the choice here too, not as its laying down
                    os.utime("%s/%s.jpg" % (self.__folder, key_of(path)),
                             (chosen, chosen))
        return changed

    def answer(self, look):
        """
            Look for what somebody wished for
            @param look as function => ({}): bytes, or None if nobody has one
            @return [str] => uris that hang differently now
        """
        if not os.path.isdir(self.__folder):
            return []
        answers = load(self.__answers)
        changed = []
        for name in sorted(os.listdir(self.__folder)):
            if not WISHES.match(name) or not self.__belongs(name[7:17]):
                continue
            for (path, wish) in load("%s/%s" % (self.__folder, name)).items():
                if self.stopped:
                    return changed
                asked = wish.get("at", 0) if isinstance(wish, dict) else None
                file = "%s/%s.jpg" % (self.__folder, key_of(path))
                # Answered since it was asked
                if asked is None or answers.get(path, 0) >= asked or (
                        os.path.exists(file) and
                        os.path.getmtime(file) >= asked):
                    continue
                try:
                    data = look(wish)
                except Exception:
                    # Nobody answered: another time
                    continue
                if data:
                    self.__write(key_of(path) + ".jpg", data)
                    if path in self.__songs:
                        self.__put(self.__songs[path], data)
                        changed.append(self.__songs[path])
                answers[path] = int(time())
                self.__write(os.path.basename(self.__answers), json.dumps(
                    answers, ensure_ascii=False).encode(
                        "utf-8", "surrogatepass"))
        return changed

    def __belongs(self, device):
        """
            True if what this device wrote counts here
            @param device as str => its id
            @return bool
        """
        return self.__devices is None or device in self.__devices

    def __write(self, name, data):
        """
            Whole or not at all
            @param name as str
            @param data as bytes
        """
        os.makedirs(self.__folder, exist_ok=True)
        path = "%s/%s" % (self.__folder, name)
        with open(path + "~", "wb") as f:
            f.write(data)
        os.replace(path + "~", path)


def which(data):
    """
        A picture's own name. The phone makes the same one
        @param data as bytes
        @return str
    """
    return sha1(data).hexdigest()[:16]


def is_gone(file, words):
    """
        Was this very picture taken back? The clocks of two devices differ,
        so its own name counts more than the time; but the same picture may
        be chosen once more later on
        @param file as str
        @param words as [(int, str/None)] => when, and which picture
        @return bool
    """
    at = os.path.getmtime(file)
    name = which(read(file) or b"")
    return any(at <= when + 600 and it == name if it else at <= when
               for (when, it) in words)


def read(path):
    """
        Read a file
        @param path as str
        @return bytes/None
    """
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def load(path):
    """
        Read notes
        @param path as str
        @return {}
    """
    try:
        found = json.loads((read(path) or b"{}").decode(
            "utf-8", "surrogatepass"))
        return found if isinstance(found, dict) else {}
    except ValueError:
        return {}
