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

from time import gmtime

from lollypop.search_index import plain

"""
    How a page can be sorted, and the tiles between the covers: a letter, a
    month, how many. The phone does the same (core/Order.kt), with the same
    tests. Nothing here needs a window or the library
"""

(NEWEST, OLDEST, AZ, ZA, MOST) = ("newest", "oldest", "az", "za", "most")
SAYS = {NEWEST: "newest first", OLDEST: "oldest first", AZ: "A to Z",
        ZA: "Z to A", MOST: "most first"}
# The orders each page offers, its own first. MOST: by how many songs an
# artist has, or how often something was played
ORDERS = {"recent": (NEWEST, OLDEST, AZ, ZA),
          "favourites": (NEWEST, OLDEST, AZ, ZA),
          "popular": (MOST, AZ, ZA),
          "albums": (AZ, ZA, NEWEST, OLDEST),
          "artists": (MOST, AZ, ZA)}
# One button each: touched again it turns round
WAYS = ((AZ, ZA), (NEWEST, OLDEST), (MOST,))

NUMBERS = "0\u20139"
SIGNS = "&"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
          "Oct", "Nov", "Dec")
HEAPS = (100, 50, 20, 10, 5, 2, 1)
MOST_SIGNS = 48   # on the sphere
# So many of the covers behind a tile are enough to make its picture
BEHIND = 24


def sorted_name(name):
    """
        A name as it is looked for in a list: small, plain letters, and "The
        Cinematic Orchestra" under C
        @param name as str
        @return str
    """
    text = plain(name).strip()
    if text.startswith("the "):
        text = text[4:]
    return text or name.strip().lower()


def letter_of(name):
    """
        The letter a name stands under. Numbers have one tile together, and
        so has what begins with neither
        @param name as str
        @return str
    """
    first = sorted_name(name)[:1]
    if first.isdigit():
        return NUMBERS
    return first.upper() if first.isalpha() else SIGNS


def month_of(seconds):
    """
        "Dec 2026", by the calendar of Greenwich
        @param seconds as int
        @return str
    """
    if not seconds or seconds <= 0:
        return SIGNS
    when = gmtime(seconds)
    return "%s %d" % (MONTHS[when.tm_mon - 1], when.tm_year)


def name_of(tile):
    """
        The name a tile is sorted by: an artist's records stand together, as
        in a shop; what names no artist stands under its own name
        @param tile as Tile
        @return str
    """
    return tile.artists.strip() or tile.name if tile.is_music else tile.name


def arrange(tiles, order, date_of):
    """
        Tiles in another order. What is given is in the page's own already
        @param tiles as [Tile]
        @param order as str
        @param date_of as function => (Tile): int, seconds
        @return [Tile]
    """
    if order == MOST:
        return list(tiles)
    if order in (AZ, ZA):
        places = {NUMBERS: 0, SIGNS: 2}

        def key(tile):
            name = name_of(tile)
            return (places.get(letter_of(name), 1), sorted_name(name),
                    tile.year or 0, sorted_name(tile.name), tile.key)
        result = sorted(tiles, key=key)
        return result if order == AZ else result[::-1]
    result = sorted(tiles, key=lambda t: (-(date_of(t) or 0), t.key))
    return result if order == NEWEST else result[::-1]


def head_of(tile, order, date_of, much_of):
    """
        What a tile stands under in this order
        @param tile as Tile
        @param order as str
        @param date_of as function => (Tile): int
        @param much_of as function => (Tile): int
        @return str
    """
    if order in (AZ, ZA):
        return letter_of(name_of(tile))
    if order in (NEWEST, OLDEST):
        return month_of(date_of(tile))
    much = much_of(tile)
    for heap in HEAPS:
        if much >= heap:
            return "1" if heap == 1 else "%d+" % heap
    return SIGNS


def marked(tiles, head, make):
    """
        A tile before each new letter, month or heap
        @param tiles as [Tile]
        @param head as function => (Tile): str
        @param make as function => (str, [Tile]): Tile, from what it says and
               all that stand behind it
        @return [Tile]
    """
    heads = [head(tile) for tile in tiles]
    behind = {}
    for (name, tile) in zip(heads, tiles):
        behind.setdefault(name, []).append(tile)
    result = []
    seen = set()
    for (name, tile) in zip(heads, tiles):
        if name not in seen:
            seen.add(name)
            result.append(make(name, behind[name]))
        result.append(tile)
    return result


def signs_of(tiles, marks, most):
    """
        A page for the other shapes: which of its tiles they show, and which
        covers belong to each letter or month
        @param tiles as [Tile] => what hangs on the wall
        @param marks as [int] => where a wall without tiles between its
               covers would have one: before which cover
        @param most as int => so many can be shown
        @return ([int], [(int, int, int)]) => the tiles shown; of each mark
                its number among them, and those of its covers, from and
                until. Marks that the wall doesn't have come after all
    """
    starts = [i for (i, tile) in enumerate(tiles) if tile.kind == "mark"]
    if len(starts) > most // 2:
        # A letter for nearly every cover: then the covers alone
        return ([i for (i, tile) in enumerate(tiles)
                 if tile.kind != "mark"][:most], [])
    if starts:
        ends = starts[1:] + [len(tiles)]
        own = [end - start - 1 for (start, end) in zip(starts, ends)]
        room = most - len(starts)
        kept = list(own)
        if sum(own) > room:
            # Every letter gives up some, spread evenly: better than no Z
            kept = [max(1, n * room // sum(own)) for n in own]
            while sum(kept) > room:
                kept[kept.index(max(kept))] -= 1
        (shown, signs) = ([], [])
        for (start, n, k) in zip(starts, own, kept):
            at = len(shown)
            shown.append(start)
            shown.extend(start + 1 + i * n // k for i in range(k))
            if k:
                signs.append((at, at + 1, len(shown)))
        return (shown, signs)
    count = min(len(tiles), most)
    marks = [at for at in marks if at < count]
    # Too many signs would hide what they point to
    if not 0 < len(marks) <= MOST_SIGNS:
        return (list(range(count)), [])
    count = min(count, most - len(marks))
    marks = [at for at in marks if at < count]
    return (list(range(count)), [
        (count + n, start, until) for (n, (start, until)) in
        enumerate(zip(marks, marks[1:] + [count]))])


def apart(tiles):
    """
        The covers without the marks among them, and where those stood
        @param tiles as [Tile]
        @return ([Tile], [(Tile, int)]) => each mark, and the cover it stood
                before
    """
    (covers, marks) = ([], [])
    for tile in tiles:
        if tile.kind == "mark":
            marks.append((tile, len(covers)))
        else:
            covers.append(tile)
    return (covers, marks)
