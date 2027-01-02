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

from difflib import SequenceMatcher
from json import dumps, loads
from random import SystemRandom
from re import compile as pattern
from unicodedata import normalize

"""
    How several devices agree about stars, playlists and right names, without
    a server. Each writes one small file into the music folder they share and
    reads the others'; whatever carries the folder carries these. Only sums:
    no window, no library, no files. The phone does the same in Kotlin
    (android/core, Sync.kt), and both must pass dev/sync-cases.

    A device's file is all it knows, not only what happened on it: every star,
    list entry and name with the moment it was changed, and who changed it.
    Taking a star away is a change like giving one. Of two, the later counts;
    that gives the same result in any order, however often, and from old
    copies. "Later" is not what a clock says, but later than all one has seen.
"""

FORMAT = 1
OURS = pattern(r"^([a-z2-7]{10})(\.plays)?(\.sync-conflict-[0-9A-Za-z-]+)?"
               r"\.json$")
LETTERS = "abcdefghijklmnopqrstuvwxyz234567"
PARTS = ("stars", "albums", "names", "moved")
GAP = 1 << 20         # between two songs of a list, so that others fit
MOST = 1 << 53        # numbers beyond that aren't whole ones everywhere
TAKEN_IN = 1          # the stamp of what an older player knew
NEAR = 3000           # ms two devices may differ about a song's length


def new_id():
    """
        A name for a device, a list or an entry of one
        @return str
    """
    chance = SystemRandom()
    return "".join(chance.choice(LETTERS) for i in range(10))


def id_of(name):
    """
        The id of a list an older player had: two devices that take in the
        same one must end with one
        @param name as str
        @return str
    """
    return "name:" + fold(name).strip()


def fold(key):
    """
        A song's place as those see it who don't tell BICEP from Bicep
        @param key as str
        @return str
    """
    return normalize("NFC", key).lower()


def said(value):
    """
        A value as text, the same one for the same value on every device
        @param value as anything JSON knows
        @return bytes
    """
    return dumps(value, ensure_ascii=False, sort_keys=True,
                 separators=(",", ":")).encode("utf-8", "surrogatepass")


def empty():
    """
        What a device knows that knows nothing
        @return {}
    """
    return {"stars": {}, "albums": {}, "names": {}, "moved": {},
            "lists": {}, "hints": {}}


#######################
# READING             #
#######################
class Newer(Exception):
    """
        Written by a newer version than this one: not to be touched
    """


def read(text):
    """
        Read a device's file
        @param text as str
        @return {}/None => None if it is no such file, or only half of one
        @raise Newer
    """
    try:
        view = loads(text)
        number = view["canzone"]
        if type(number) is not int:
            return None
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    if number > FORMAT:
        raise Newer(str(number))
    for part in list(PARTS) + ["lists", "hints", "plays"]:
        if not isinstance(view.get(part, {}), dict):
            return None
    # Whose it is. A file that says that in no way we know would stop
    # every look into the folder
    sets = view.get("sets", [])
    if not isinstance(sets, list) or\
            not all(isinstance(one, str) for one in sets):
        return None
    for part in PARTS:
        view[part] = {k: e for (k, e) in view.get(part, {}).items()
                      if is_entry(e) and (part != "moved" or
                                          isinstance(e.get("to"), str))}
    view["lists"] = {k: one for (k, one) in view.get("lists", {}).items()
                     if isinstance(one, dict) and
                     isinstance(one.get("items", {}), dict)}
    for one in view["lists"].values():
        for what in ("name", "gone"):
            if not is_entry(one.get(what)):
                one[what] = {"t": 0, "by": "", "v": "" if what == "name"
                             else 0}
        one["items"] = {k: e for (k, e) in one.get("items", {}).items()
                        if is_entry(e) and isinstance(e.get("song"), str) and
                        type(e.get("at")) is int}
    view["hints"] = {k: h for (k, h) in view.get("hints", {}).items()
                     if isinstance(h, list) and len(h) > 1 and
                     type(h[0]) is int and type(h[1]) is int}
    return view


def is_entry(value):
    """
        True for something with a moment and somebody who changed it
        @param value as anything
        @return bool
    """
    return isinstance(value, dict) and type(value.get("t")) is int and\
        0 <= value["t"] < MOST and isinstance(value.get("by"), str)


#######################
# AGREEING            #
#######################
def later(a, b):
    """
        The one of two changes that counts
        @param a as {}/None
        @param b as {}/None
        @return {}/None
    """
    if a is None or b is None:
        return b if a is None else a
    (x, y) = ((a["t"], a["by"]), (b["t"], b["by"]))
    if x != y:
        return a if x > y else b
    return fuller(a, b)


def fuller(a, b):
    """
        The one of two tellings of the same thing that says more: an older
        version may have left out what it didn't know
        @param a as anything JSON knows
        @param b as anything
        @return a or b
    """
    (x, y) = (said(a), said(b))
    return a if (len(x), x) >= (len(y), y) else b


def merge(views):
    """
        What several devices know together. The same in any order, however
        often it is done, and from whatever old copies
        @param views as [{}]
        @return {}
    """
    whole = empty()
    for view in views:
        for part in PARTS:
            for (key, entry) in view.get(part, {}).items():
                whole[part][key] = later(whole[part].get(key), entry)
        for (key, hint) in view.get("hints", {}).items():
            whole["hints"][key] = fuller(whole["hints"].get(key, hint), hint)
        for (key, one) in view.get("lists", {}).items():
            kept = whole["lists"].setdefault(key, {"items": {}})
            for (what, value) in one.items():
                if what == "items":
                    for (i, item) in value.items():
                        kept["items"][i] = later(kept["items"].get(i), item)
                elif is_entry(value) and (what not in kept or
                                          is_entry(kept[what])):
                    kept[what] = later(kept.get(what), value)
                elif what not in kept or not is_entry(kept[what]):
                    kept[what] = fuller(kept.get(what, value), value)
    return whole


def clock_of(views):
    """
        The highest stamp anywhere
        @param views as [{}]
        @return int
    """
    highest = 0
    for view in views:
        clock = view.get("clock", 0)
        if type(clock) is int and 0 <= clock < MOST:
            highest = max(highest, clock)
        for part in PARTS:
            for entry in view.get(part, {}).values():
                highest = max(highest, entry["t"])
        for one in view.get("lists", {}).values():
            for entry in [v for v in one.values() if is_entry(v)] + list(
                    one["items"].values()):
                highest = max(highest, entry["t"])
    return highest


def stamp(now, clock):
    """
        The moment of a change: later than everything one has seen, whatever
        the clocks say
        @param now as int => ms since 1970
        @param clock as int => the highest stamp seen
        @return int
    """
    return max(now, clock + 1)


#######################
# WHAT IT MEANS       #
#######################
def follow(moved, key):
    """
        Where a song is now that was renamed, perhaps more than once
        @param moved as {str: {}}
        @param key as str
        @return str
    """
    way = [key]
    while way[-1] in moved:
        to = moved[way[-1]]["to"]
        if to in way:
            # Round in a circle: the latest move is right
            circle = way[way.index(to):]
            return max((moved[k]["t"], moved[k]["by"], moved[k]["to"])
                       for k in circle)[2]
        way.append(to)
    return way[-1]


def current(view, part):
    """
        A part's entries under the names their songs have now
        @param view as {}
        @param part as str => "stars", "albums" or "names"
        @return {str: {}}
    """
    result = {}
    for (key, entry) in view[part].items():
        now = follow(view["moved"], key)
        result[now] = later(result.get(now), entry)
    return result


def songs_of(view, one):
    """
        A list's songs, in order
        @param view as {}
        @param one as {} => a list
        @return [(str, str)] => entry, song
    """
    items = [(e["at"], i, follow(view["moved"], e["song"]))
             for (i, e) in one["items"].items() if not e.get("gone")]
    return [(i, song) for (at, i, song) in sorted(items)]


def is_gone(one):
    """
        True if a list was removed, and nothing put into it afterwards
        @param one as {}
        @return bool
    """
    gone = one["gone"]
    return bool(gone.get("v")) and not any(
        (e["t"], e["by"]) > (gone["t"], gone["by"]) and not e.get("gone")
        for e in one["items"].values())


class Files:
    """
        The songs that are on this device, found by the names others gave
        them
    """

    def __init__(self, songs):
        """
            Init files
            @param songs as {str: (int, int)} => place in the music folder:
                   bytes, ms
        """
        self.__songs = songs
        self.__folded = {}
        self.__sizes = {}
        for (song, (size, long)) in songs.items():
            self.__folded.setdefault(fold(song), []).append(song)
            self.__sizes.setdefault(size, []).append(song)

    def find(self, key, hint=None):
        """
            Which song somebody means
            @param key as str
            @param hint as [int, int]/None => its bytes and ms
            @return str/None => None if it isn't here, or if it could be two
        """
        if key in self.__songs:
            return key
        same = self.__folded.get(fold(key), [])
        if same:
            return same[0] if len(same) == 1 else None
        if hint and hint[0] > 0:
            # Renamed while nobody looked
            same = [s for s in self.__sizes.get(hint[0], [])
                    if abs(self.__songs[s][1] - hint[1]) <= NEAR]
            if len(same) == 1:
                return same[0]
        return None


#######################
# LISTS               #
#######################
def between(before, after, count):
    """
        Places for songs put between two others
        @param before as int/None
        @param after as int/None
        @param count as int
        @return [int]/None => None if there is no room any more
    """
    if after is None:
        return [(before or 0) + GAP * (i + 1) for i in range(count)]
    if before is None:
        return [after - GAP * (count - i) for i in range(count)]
    step = (after - before) // (count + 1)
    return None if step < 1 else [before + step * (i + 1)
                                  for i in range(count)]


def change_list(view, one, wanted, t, by, known=lambda song: song):
    """
        Make a list hold these songs in this order, with as few changes as
        that takes
        @param view as {}
        @param one as {} => a list of it, changed in place
        @param wanted as [str]
        @param t as int => stamp of the changes
        @param by as str => device
        @param known as callable => (str), a song's name here; None if it
               isn't on this device: such entries stay where they are
        @return int => how many changes
    """
    all_ = songs_of(view, one)
    here = [(i, known(song)) for (i, song) in all_]
    here = [(i, song) for (i, song) in here if song is not None]
    items = one["items"]
    changes = 0
    for (what, a, b, c, d) in reversed(SequenceMatcher(
            None, [song for (i, song) in here], wanted,
            False).get_opcodes()):
        if what == "equal":
            continue
        for (i, song) in here[a:b]:
            items[i] = dict(items[i], gone=1, t=t, by=by)
            changes += 1
        if d > c:
            before = items[here[a - 1][0]]["at"] if a else None
            after = items[here[b][0]]["at"] if b < len(here) else None
            if after is None:
                # Behind everything, also behind what isn't here
                before = max([e["at"] for e in items.values()
                              if not e.get("gone")] + (
                                  [before] if before is not None else []),
                             default=None)
            places = between(before, after, d - c)
            if places is None:
                # No room left: all of them get new places
                for (n, (i, song)) in enumerate(songs_of(view, one)):
                    items[i] = dict(items[i], at=GAP * (n + 1), t=t, by=by)
                return changes + 1 + change_list(view, one, wanted, t, by,
                                                 known)
            for (song, at) in zip(wanted[c:d], places):
                items[new_id()] = {"t": t, "by": by, "song": song, "at": at,
                                   "gone": 0}
                changes += 1
    return changes


#######################
# PLAYS               #
#######################
def plays_of(files):
    """
        How often songs were played everywhere: each device counts its own
        @param files as [(str, {})] => device, its plays as read
        @return {str: (int, int)} => how often, and when last
    """
    each = {}
    for (device, view) in files:
        for (key, value) in view.get("plays", {}).items():
            if isinstance(value, list) and len(value) > 1 and\
                    type(value[0]) is int and type(value[1]) is int:
                # Two copies of one device's file: it only ever counts up
                (count, last) = each.get((device, key), (0, 0))
                each[(device, key)] = (max(count, value[0]),
                                       max(last, value[1]))
    result = {}
    for ((device, key), (count, last)) in each.items():
        (all_, when) = result.get(key, (0, 0))
        result[key] = (all_ + count, max(when, last))
    return result
