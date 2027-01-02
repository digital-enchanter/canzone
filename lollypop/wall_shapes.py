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

from array import array
from math import (acos, asin, atan2, ceil, cos, floor, hypot, pi, radians,
                  sin, sqrt)
from random import Random

"""
    Where the covers hang: on the wall, on a wall that runs sideways, on the
    inside of a sphere, or as the stones of one big picture. Only sums, no
    window and no chip, so that they can be tried out by themselves, and
    taken along to the phone.
"""

(WALL, SIDE, SPHERE, PICTURE) = range(4)
NAMES = ("wall", "side", "sphere", "picture")

LEAST = 420                # places on a sphere, however few the covers
BAND = 2                   # rows above and below eye level that are always full
WIDEST = radians(10.5)     # from one place to the next
FIXED = 16
LOOSE = 8


#######################
# THE SPHERE          #
#######################
class Sphere:
    """
        Rings of places on the inside of a sphere, the first in front of the
        eye, the next around it, and so on to the back
    """

    def __init__(self, count):
        """
            Init sphere
            @param count as int => covers it must hold
        """
        self.step = WIDEST
        while True:
            self.__rings = {}
            half = int((pi / 2 - self.step * 0.35) / self.step)
            for j in range(-half, half + 1):
                lat = j * self.step
                self.__rings[j] = (lat, max(1, int(
                    2 * pi * cos(lat) / self.step + 1e-6)))
            if sum(n for (lat, n) in self.__rings.values()) >=\
                    max(LEAST, count):
                break
            self.step *= 0.985
        places = []
        for (j, (lat, n)) in self.__rings.items():
            for k in range(n):
                lon = k * 2 * pi / n
                lon = lon - 2 * pi if lon > pi else lon
                places.append((acos(max(-1, min(1, cos(lat) * cos(lon)))),
                               j, k, lon, lat))
        places.sort()
        self.places = [(lon, lat) for (a, j, k, lon, lat) in places]
        self.__ranks = {(j, k): i for (i, (a, j, k, lon, lat)) in
                        enumerate(places)}

    def at(self, lon, lat, rest):
        """
            Which place lies there
            @param lon as float
            @param lat as float
            @param rest as float => a cover's part of its place
            @return int/None
        """
        j = round(lat / self.step)
        if j not in self.__rings:
            return None
        (middle, n) = self.__rings[j]
        wide = 2 * pi / n
        k = round(lon / wide)
        most = self.step * rest / 2
        if abs(lat - middle) > most or\
                abs(lon - k * wide) * cos(middle) > most:
            return None
        return self.__ranks[(j, k % n)]


def turned(yaw, pitch):
    """
        The sphere, turned so that the eye looks that way
        @param yaw as float => to the right
        @param pitch as float => up
        @return [float] => a matrix, column by column
    """
    (cy, sy, cp, sp) = (cos(yaw), sin(yaw), cos(pitch), sin(pitch))
    return [cy, -sp * sy, -cp * sy, 0, cp, -sp, sy, sp * cy, cp * cy]


def looked_at(x, y, w, h, focal, look, lean=(0, 0, 0)):
    """
        Which way a point of the window lies, seen from inside
        @param x as float => px
        @param y as float
        @param w as float
        @param h as float
        @param focal as float
        @param look as [float] => see turned()
        @param lean as (float, float, float) => where the eye is
        @return (float, float) => lon, lat
    """
    v = ((x - w / 2) * 2 / h / focal, (h / 2 - y) * 2 / h / focal, -1)
    size = sqrt(sum(a * a for a in v))
    v = [a / size for a in v]
    # From where the eye is to the sphere around the middle
    b = sum(a * c for (a, c) in zip(v, lean))
    s = -b + sqrt(max(0, b * b + 1 - sum(a * a for a in lean)))
    p = [c + s * a for (a, c) in zip(v, lean)]
    d = [sum(look[i * 3 + j] * p[j] for j in range(3)) for i in range(3)]
    return (atan2(d[0], -d[2]), asin(max(-1, min(1, d[1]))))


def seen_at(lon, lat, w, h, focal, look, lean=(0, 0, 0)):
    """
        The other way round: where a place shows in the window
        @return (float, float, float) => px, px, how far; far <= 0 is behind
    """
    d = (cos(lat) * sin(lon), sin(lat), -cos(lat) * cos(lon))
    c = [sum(look[i * 3 + j] * d[i] for i in range(3)) - lean[j]
         for j in range(3)]
    if c[2] > -0.05:
        return (0, 0, -c[2])
    return (w / 2 + c[0] / -c[2] * focal * h / 2,
            h / 2 - c[1] / -c[2] * focal * h / 2, -c[2])


#######################
# FLAT WALLS          #
#######################
def at_side(x, y, rows, pitch, scrolled, top, count, rest):
    """
        Which cover of the sideways wall lies there
        @return int/None
    """
    (column, row) = ((x + scrolled) / pitch, (y - top) / pitch)
    (c, r) = (floor(column), floor(row))
    most = rest / 2
    if not 0 <= r < rows or c < 0 or abs(column - c - 0.5) > most or\
            abs(row - r - 0.5) > most:
        return None
    i = c * rows + r
    return i if i < count else None


def columns_of(count, rows):
    """
        How many columns the sideways wall has
        @return int
    """
    return ceil(count / max(1, rows))


#######################
# THE BIG PICTURE     #
#######################
def cells_for(w, h, rows):
    """
        A window laid out with small square stones
        @param w as float
        @param h as float
        @param rows as int
        @return (int, int, float) => across, down, px of one
    """
    cell = h / rows
    return (ceil(w / cell / 2) * 2, rows, cell)


def compose(target, covers, across, down, seed=1):
    """
        Lay a picture with covers: for each cell the one that comes closest,
        in brightness first and in colour, without the same one everywhere
        @param target as bytes => the picture, 3 points a cell, red green blue
        @param covers as bytes => all covers, 3 by 3 points each
        @param across as int
        @param down as int
        @return ([int], [(float, float, float)]) => a cover for each cell,
                and the picture's own colour there
    """
    import numpy as np
    t = np.frombuffer(target, np.uint8).reshape(down, 3, across, 3, 3)
    t = t.transpose(0, 2, 1, 3, 4).reshape(-1, 9, 3).astype(np.float32) / 255
    c = np.frombuffer(covers, np.uint8).reshape(-1, 9, 3)
    c = c.astype(np.float32) / 255
    # Brightness counts most: that is what makes a picture out of many
    seen = np.array([[0.299, 0.587, 0.114], [-0.169, -0.331, 0.5],
                     [0.5, -0.419, -0.081]], np.float32).T *\
        np.array([1.7, 0.8, 0.8], np.float32)

    def features(a):
        a = a @ seen
        middle = a.mean(1, keepdims=True)
        return np.concatenate([middle * 3, (a - middle) * 0.9],
                              1).reshape(len(a), -1)
    (ft, fc) = (features(t), features(c))
    # Stones times covers, in numbers of four bytes: with 2,048 covers on a
    # large screen that is hundreds of megabytes. So it is one table, worked
    # out in its own place, and not three of them for a moment
    far = ft @ fc.T
    far *= -2
    far += (ft ** 2).sum(1)[:, None]
    far += (fc ** 2).sum(1)[None]
    (cells, count) = far.shape
    # A cover that hangs there already is less welcome
    worth = float(np.median(far.min(1))) + 0.02
    price = worth * 1.6 / max(1, cells / count)
    used = np.zeros(count, np.float32)
    chosen = np.full(cells, -1, np.int32)
    order = np.random.default_rng(seed).permutation(cells)
    # Where the picture says most, the choice is free the longest
    order = order[np.argsort(-t.std((1, 2))[order], kind="stable")]
    for cell in order:
        cost = far[cell] + used
        for near in (cell - 1, cell + 1, cell - across, cell + across):
            if 0 <= near < cells and chosen[near] >= 0:
                cost[chosen[near]] += worth * 6
        best = int(cost.argmin())
        chosen[cell] = best
        used[best] += price
    return (chosen.tolist(), [tuple(v) for v in t.mean(1).tolist()])


#######################
# STONES              #
#######################
def around(signs, sphere):
    """
        The covers around the eye in their own order: from the front to the
        right, all the way round. The signs, letters or months, stand at eye
        level like those of a compass, each one with its first cover beside
        it, as on the wall: a letter with another letter beside it would look
        as if nothing stood behind it. The rest of its covers hang above and
        below. The phone does the same
        @param signs as [(int, int, int)] => its own number, and those of
               its covers, from and until
        @param sphere as Sphere
        @return [int] => what hangs at each place of the sphere, or -1
    """
    size = len(sphere.places)
    found = [-1] * size
    many = sum(until - start for (at, start, until) in signs)
    if not many:
        return found
    turns = [lon + 2 * pi if lon < -1e-9 else lon
             for (lon, lat) in sphere.places]
    lats = [lat for (lon, lat) in sphere.places]
    places = sorted(range(size), key=lambda r: (turns[r], -lats[r]))
    # What hangs to the right of each place, in its own row
    (rows, right) = ({}, {})
    for r in places:
        rows.setdefault(round(lats[r] / sphere.step), []).append(r)
    for row in rows.values():
        right.update(zip(row, row[1:] + row[:1]))
    before = 0
    for (at, start, until) in signs:
        wanted = turns[places[min(size - 1, size * before // many)]] + (
            sphere.step / 2 if before else 0)
        before += until - start

        def away(rank):
            far = abs(turns[rank] - wanted)
            return hypot(1.6 * min(far, 2 * pi - far) * cos(lats[rank]),
                         lats[rank])
        # Where few covers belong to each, several signs want the same
        # place: they stand one above the other rather than run away
        free = [r for r in places if found[r] < 0]
        place = min([r for r in free if right[r] != r and
                     found[right[r]] < 0] or free, key=away)
        found[place] = at
        if until > start and found[right[place]] < 0:
            found[right[place]] = start
    # The rest goes to the other covers, to each sign as much as it has covers.
    # Where there is more room than covers they hang there again, but no more
    # than three times, except to fill five rows: a small collection is a band
    # around the horizon, and reach() says how far it goes
    free = [r for r in places if found[r] < 0]
    hung = set(found)
    rests = [until - start - (start in hung) for (at, start, until) in signs]
    more = len(free) - sum(rests)
    (done, need, first) = (0, 0, 0)
    for ((at, start, until), rest) in zip(signs, rests):
        own = until - start
        done += own
        need += rest
        last = need + more * done // many
        room = free[first:last]
        room.sort(key=lambda r: abs(lats[r]))
        rows = sum(1 for r in room if abs(lats[r]) < (BAND + 0.5) *
                   sphere.step)
        near = set(room[:max(3 * own, rows)])
        room = [r for r in free[first:last] if r in near]
        # Each round begins with another one: no cover beside itself. The
        # first of them hangs beside its sign already
        for (n, rank) in enumerate(room, own - rest):
            found[rank] = start + (n + n // own * max(1, own * 2 // 5)) % own
        first = last
    return found


def reach(hangs, sphere):
    """
        How far up and down the covers go without a gap
        @param hangs as [int]/None => see around(); None: all over
        @param sphere as Sphere
        @return float => radians from the horizon
    """
    if hangs is None:
        return pi / 2
    rows = {}
    for ((lon, lat), cover) in zip(sphere.places, hangs):
        row = round(abs(lat) / sphere.step)
        rows[row] = rows.get(row, True) and cover >= 0
    full = 0
    while rows.get(full + 1):
        full += 1
    return pi / 2 if full == max(rows) else (full + 0.5) * sphere.step


class Stones:
    """
        A cover may be needed more than once: to fill the sphere, and as many
        stones of the picture. Each copy starts out from the cover itself
    """

    def __init__(self, count, sphere, before, after, hangs=None, behind=(),
                 narrow=(), thin=0.3, under=()):
        """
            Init stones
            @param count as int => covers
            @param sphere as Sphere
            @param before as {(int, int): (int, (float, float, float))}
                   => the picture that is there: cell => cover, colour
            @param after as the same => the picture that comes
            @param hangs as [int]/None => see around(); None: one after the
                   other from the front to the back
            @param behind as [int] => the last ones are signs that only the
                   sphere shows: out of which cover each of them grows
            @param narrow as {int} => letters: narrower than a cover
            @param thin as float => by how much
            @param under as [(int, float, float, (float, float, float),
                   float)] => a picture that lies under the one that comes
                   until that is whole, its stones in places and of a size
                   of their own: the cover, where, the colour there, and
                   how many times a stone of the new one
        """
        real = count - len(behind)
        self.fixed = array("f")
        self.loose = array("f")
        self.of = [[] for i in range(count)]
        self.at_place = {}
        self.in_cell = {}
        # They come first: what is drawn later lies above
        below = []
        for (i, x, y, color, size) in under:
            if i < count:
                number = i if i < real else behind[i - real]
                below.append((i, len(self.loose) // LOOSE))
                self.fixed.extend((-number - 1, -number - 1, pi, 0, x, y, x,
                                   y, *color, size, *color, 0))
                # Too late for the way from the old picture to the new: they
                # stay as they are for all of it
                self.loose.extend((i, -1, 0, 0, 0, 0, 0, 3))
        spots = [[] for i in range(count)]
        for (rank, spot) in enumerate(sphere.places):
            if hangs is not None:
                if hangs[rank] >= 0:
                    spots[hangs[rank]].append((rank, spot))
            elif rank < count or count < LEAST:
                spots[rank % count].append((rank, spot))
        cells = ([[] for i in range(count)], [[] for i in range(count)])
        for (all_, picture) in zip(cells, (before, after)):
            for (cell, (cover, color)) in picture.items():
                if cover < count:
                    all_[cover].append((cell, color))
        chance = Random(count)
        for i in range(count):
            (old, new) = (cells[0][i], cells[1][i])
            for j in range(max(1, len(spots[i]), len(old), len(new))):
                stone = len(self.loose) // LOOSE
                self.of[i].append(stone)
                if j < len(spots[i]):
                    (rank, (lon, lat)) = spots[i][j]
                    self.at_place[rank] = stone
                    size = 1
                else:
                    ((lon, lat), size) = (spots[i][0][1] if spots[i]
                                          else (pi, 0), 0)
                a = old[j] if j < len(old) else None
                b = new[j] if j < len(new) else None
                if b is not None:
                    self.in_cell[b[0]] = stone
                ((ax, ay), ca) = a or b or ((0, 0), (0, 0, 0))
                ((bx, by), cb) = b or a or ((0, 0), (0, 0, 0))
                if i in narrow:
                    # No stone of a picture: there is room to say it here
                    ax = -thin
                number = i if i < real else behind[i - real]
                # Sideways and on the wall: below 0 it isn't seen there
                (side, wall) = (number, number + 1) if j == 0 and i < real\
                    else (-number - 1,) * 2
                self.fixed.extend((
                    side, wall, lon, lat, ax, ay, bx, by,
                    *ca, 1 if a else 0, *cb, 1 if b else 0))
                self.loose.extend((i, -1, 0, 0, size, 0, 0,
                                   chance.random()))
        # Each cover's own stones first: the first of them is the one that
        # hangs on the wall
        for (i, stone) in below:
            self.of[i].append(stone)

    def hang(self, numbers, unseen):
        """
            Say where on the wall each cover hangs
            @param numbers as [float] => counted row by row
            @param unseen as {int} => those that aren't seen there
        """
        for (i, (of, number)) in enumerate(zip(self.of, numbers)):
            for (j, stone) in enumerate(of):
                self.fixed[stone * FIXED + 1] = number + 1 if j == 0 and\
                    i not in unseen else -number - 1

    def __len__(self):
        """
            How many
            @return int
        """
        return len(self.loose) // LOOSE

    def one(self, stone):
        """
            All numbers of a stone
            @param stone as int
            @return array("f")
        """
        return self.fixed[stone * FIXED:(stone + 1) * FIXED] +\
            self.loose[stone * LOOSE:(stone + 1) * LOOSE]

