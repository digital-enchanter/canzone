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

from functools import lru_cache
from math import cos, gcd, log10, log2, pi, tan

"""
    The equalizer's sums: eighteen pitches, how a pull bends them, which cover
    hangs where, and how loud the loudest of it gets. Nothing here knows the
    window, the library or the player: it can be tried by itself.
"""

# The middle of each band, and how wide it is: from the one before. These are
# Clementine's, by way of Lollypop
HZ = (55, 77, 110, 156, 220, 311, 440, 622, 880, 1200, 1800, 2500, 3500,
      5000, 7000, 10000, 14000, 20000)
WIDTHS = tuple(b - a for (a, b) in zip((0,) + HZ, HZ))
BANDS = len(HZ)
MOST = 12         # dB, up and down

# A column is nine covers high, and five of them are the song as it was made
HIGH = 9
EVEN = 5
EACH = 3          # dB, a cover
OFTEN = 3         # so many times one cover may hang there

# One pull bends the line, not one point of it: the neighbours come along,
# less and less
PULL = (1, 0.72, 0.36, 0.1)

FLAT = "Flat"
OWN = "Your own"
PRESETS = {
    FLAT: (0,) * BANDS,
    "Bass": (12, 12, 12, 11, 10, 8, 6, 4, 2, 0, -1, -2, -3, -5, -6, -8, -8,
             -8),
    "Vocal": (2, -1, -1, -1, 2, 2, 4, 3, 4, 4, 3, 2, 0, 0, 0, 0, -1, -1),
    "Rock": (3, -3, -2, -2, -2, -2, -2, -2, -1, -1, -1, -1, 0, 1, 2, 3, 4,
             5),
    "Classical": (3, 2, 1, 0, 2, 1, 2, 1, 2, 3, 1, 1, 1, 2, 4, 3, 2, 1),
    "Bass and treble": (8, 7, 6, 4, 1, -2, -4, -3, 0, 2, 4, 6, 7, 8, 9, 9,
                        10, 10),
    "Jazz": (0, 1, 2, 2, 3, 1, 2, 0, 0, 2, 1, 2, 4, 3, 3, 2, 1, 0),
    "Pop": (1, -1, -3, 0, 1, 2, 3, 1, 1, 2, 0, -1, -2, 0, 1, 2, 2, 2),
    "Acoustic": (3, 2, 2, 2, 3, 2, 2, 3, 2, 4, 2, 2, 1, 1, 4, 5, 7, 8),
    "Dance": (11, 11, 8, 8, 8, 5, 5, 0, 0, 0, 0, -5, -5, -5, -8, -8, 0, 0),
    "Club": (0, 0, 0, 1, 2, 3, 4, 5, 5, 5, 5, 4, 2, 1, 0, 0, 0, 0),
    "Disco": (3, 3, 1, 1, 3, 1, 1, 1, 2, 6, 5, 4, 3, 2, 2, 2, 2, 1),
    "Drum'n'bass": (3, 4, 3, 2, 2, 1, 0, 0, 1, 3, 5, 3, 2, 1, 2, 2, 1, 2),
    "Metal": (4, 5, 5, 3, 0, -1, -2, -1, 0, 1, 1, 1, 1, 0, -1, -1, -1, -1),
    "Heavy metal": (4, 3, 2, 3, 6, 6, 6, 6, 6, 5, 4, 3, 3, 3, 2, 2, 2, 1),
    "Latin": (0, -2, -1, 0, 1, 1, 2, 2, 3, 4, 1, 2, 2, 2, 3, 2, 1, 1),
    "New age": (3, 1, 3, 2, 2, 2, 3, 2, 0, 2, 4, 1, 3, 2, 4, 2, 1, 1),
    "Party": (7, 7, 7, 7, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 7),
    "Reggae": (0, 0, 0, -1, -3, -5, -8, -4, 0, 3, 4, 4, 4, 3, 1, 0, 0, 0),
    "Techno": (6, 7, 7, 6, 4, 2, -1, -3, -2, 0, 2, 3, 4, 4, 4, 3, 2, 1)}


def held(value):
    """
        Within what a column can show
        @param value as float => dB
        @return float
    """
    return max(-MOST, min(MOST, value))


def whole(gains):
    """
        Eighteen numbers, whatever was in the settings
        @param gains as [float]
        @return [float]
    """
    gains = [held(float(g)) for g in gains][:BANDS]
    return gains + [0.0] * (BANDS - len(gains))


def bend(gains, band, by, is_alone=False):
    """
        Pull a column up or down
        @param gains as [float] => as they were when the pull began
        @param band as int
        @param by as float => dB
        @param is_alone as bool => the neighbours stay
        @return [float]
    """
    result = []
    for (i, gain) in enumerate(gains):
        far = abs(i - band)
        share = (far == 0) if is_alone else\
            PULL[far] if far < len(PULL) else 0
        result.append(held(gain + by * share))
    return result


def settled(gains):
    """
        When the hand lets go: nearly nothing is nothing
        @param gains as [float]
        @return [float]
    """
    return [0.0 if abs(g) < 0.3 else round(g, 1) for g in gains]


def name_of(gains):
    """
        Which of the ready ones it is
        @param gains as [float]
        @return str => "Your own" if it is none of them
    """
    for (name, values) in PRESETS.items():
        if all(abs(held(v) - g) < 0.05 for (v, g) in zip(values, gains)):
            return name
    return OWN


def in_covers(gain):
    """
        How high a column stands
        @param gain as float => dB
        @return float => covers
    """
    return EVEN + held(gain) / EACH


def spoken(gain):
    """
        A loudness as people write it
        @param gain as float
        @return str
    """
    rounded = round(gain)
    return "%s%d dB" % ("+" if rounded > 0 else "\u2212" if rounded < 0
                        else "", abs(rounded))


def pitch(band):
    """
        A pitch as people write it
        @param band as int
        @return str
    """
    hz = HZ[band]
    return "%d Hz" % hz if hz < 1000 else "%g kHz" % (hz / 1000)


@lru_cache(maxsize=8)
def places(count, columns=BANDS, rows=HIGH):
    """
        Which cover hangs where. None may hang more than three times, and
        where that isn't enough the place stays a plain tile
        @param count as int => how many covers there are
        @return ((int/None)) => column by column, from the bottom
    """
    total = columns * rows
    if count < 1:
        return ((None,) * rows,) * columns
    if count >= total:
        # The newest at the top of what is seen, side by side
        return tuple(tuple((EVEN - 1 - r) % rows * columns + c
                           for r in range(rows)) for c in range(columns))
    if count * OFTEN >= total:
        step = apart(count, columns, rows)
        return tuple(tuple((c * rows + r) * step % count
                           for r in range(rows)) for c in range(columns))
    # Few: strewn evenly, by the numbers that lie farthest from every
    # fraction in two directions
    order = sorted(((c * 0.7548776662466927 + r * 0.5698402909980532) % 1,
                    c, r) for c in range(columns) for r in range(rows))
    hung = {}
    copies = [[] for i in range(count)]
    for turn in range(OFTEN):
        # In every round each cover hangs once, as far as can be from where
        # it hangs already
        free = list(range(count))
        for (key, c, r) in order[turn * count:(turn + 1) * count]:
            best = max(free, key=lambda i: min(
                [(c - x) ** 2 + (r - y) ** 2 for (x, y) in copies[i]] or
                [0]))
            free.remove(best)
            copies[best].append((c, r))
            hung[(c, r)] = best

    def is_beside_itself(place, cover):
        (c, r) = place
        return any(hung.get((c + x, r + y)) == cover for x in (-1, 0, 1)
                   for y in (-1, 0, 1) if (x, y) != (0, 0))
    # The last of a round has no choice: it changes places with another
    for place in list(hung):
        if count > 3 and is_beside_itself(place, hung[place]):
            for other in hung:
                (a, b) = (hung[place], hung[other])
                (hung[place], hung[other]) = (b, a)
                if a != b and not is_beside_itself(place, b) and\
                        not is_beside_itself(other, a):
                    break
                (hung[place], hung[other]) = (a, b)
    return tuple(tuple(hung.get((c, r)) for r in range(rows))
                 for c in range(columns))


def strewn(band, row, count):
    """
        Which of some colours a plain tile gets: evenly mixed, however many
        there are
        @param band as int
        @param row as int
        @param count as int
        @return int
    """
    return int(((band * 0.7548776662466927 + row * 0.5698402909980532 +
                 0.37) % 1) * count)


def apart(count, columns, rows):
    """
        How to go through the covers so that the same one never hangs near
        itself
        @param count as int
        @return int
    """
    (best, farthest) = (1, -1)
    for step in range(1, count):
        if gcd(step, count) != 1:
            continue
        near = columns * columns
        for right in range(4):
            for up in range(-4, 5):
                far = right * right + up * up
                if (right, up) > (0, 0) and far < near and\
                        (right * rows + up) * step % count == 0:
                    near = far
        if near > farthest:
            (best, farthest) = (step, near)
        if farthest > 16:
            break
    return best


def coefficients(band, gain, rate):
    """
        What GStreamer's equalizer makes of a band (setup_peak_filter in its
        gstiirequalizer.c)
        @return (float, float, float, float, float) => a0 a1 a2 b1 b2
    """
    turn = 2 * cos(2 * pi * min(0.5, HZ[band] / rate))
    alpha = tan(min(pi - 1e-8, 2 * pi * WIDTHS[band] / rate) / 2)
    scale = 10 ** (gain / 40)
    (up, down) = (alpha * scale, alpha / scale)
    b0 = 1 + down
    return ((1 + up) / b0, -turn / b0, (1 - up) / b0, turn / b0,
            -(1 - down) / b0)


def there(rate):
    """
        How many of the bands a sound at this rate has. Its pitches end at
        half the rate: a band whose middle lies there or above has nothing
        to work at, and is left out
        @param rate as int
        @return int
    """
    return sum(1 for h in HZ if h < rate / 2)


@lru_cache(maxsize=16)
def points(rate):
    """
        Where the curve is looked at: from low to the highest pitch there
        is, twelve times in every doubling, and at the middle of every band
        @param rate as int
        @return ((float, float)) => cos w and cos 2w
    """
    top = rate / 2
    count = max(1, round(12 * log2(max(2.0, top / 30))))
    hz = [30 * (top / 30) ** (i / count) for i in range(count + 1)] + [
        h for h in HZ if h < top]
    return tuple((cos(2 * pi * h / rate), cos(4 * pi * h / rate))
                 for h in sorted(hz))


def heard(filters, turns, rate):
    """
        How much louder some pitches get when all bands work together
        @param filters as [float] => what the bands are set to, dB
        @param turns as ((float, float)) => cos w and cos 2w of each pitch
        @param rate as int
        @return [float] => dB
    """
    curve = [1.0] * len(turns)
    for (band, gain) in enumerate(filters):
        if abs(gain) < 0.01 or HZ[band] >= rate / 2:
            continue
        (a0, a1, a2, b1, b2) = coefficients(band, gain, rate)
        (n0, n1, n2) = (a0 * a0 + a1 * a1 + a2 * a2, 2 * a1 * (a0 + a2),
                        2 * a0 * a2)
        (d0, d1, d2) = (1 + b1 * b1 + b2 * b2, 2 * b1 * (b2 - 1), -2 * b2)
        curve = [v * (n0 + n1 * c + n2 * cc) / (d0 + d1 * c + d2 * cc)
                 for (v, (c, cc)) in zip(curve, turns)]
    return [10 * log10(max(v, 1e-9)) for v in curve]


@lru_cache(maxsize=16)
def middles(rate):
    """
        The middle of every band that is there, as heard() wants it
        @param rate as int
        @return ((float, float))
    """
    return tuple((cos(2 * pi * h / rate), cos(4 * pi * h / rate))
                 for h in HZ[:there(rate)])


@lru_cache(maxsize=16)
def undoing(rate):
    """
        What undoes the bands' talking into each other: the inverse of how
        much of each is heard in the middle of every other
        @param rate as int
        @return [[float]] => as many lines as there are bands at this rate
    """
    n = there(rate)
    each = [heard([6.0 if j == i else 0.0 for j in range(n)], middles(rate),
                  rate) for i in range(n)]
    lines = [[each[i][row] / 6 for i in range(n)] +
             [float(row == i) for i in range(n)] for row in range(n)]
    for i in range(n):
        best = max(range(i, n), key=lambda k: abs(lines[k][i]))
        (lines[i], lines[best]) = (lines[best], lines[i])
        by = lines[i][i] or 1e-9
        lines[i] = [v / by for v in lines[i]]
        for k in range(n):
            if k != i and lines[k][i]:
                by = lines[k][i]
                lines[k] = [v - by * w for (v, w) in zip(lines[k], lines[i])]
    return [line[n:] for line in lines]


@lru_cache(maxsize=256)
def filters_for(gains, rate=44100):
    """
        What the bands have to be set to so that one hears what the columns
        show. They overlap: set to +12 as they are, eight neighbours make
        +22. How much they overlap depends on the rate of the sound, and so
        does which of them are there at all
        @param gains as (float) => dB, as shown
        @param rate as int => of the sound that plays
        @return (float) => dB, within what GStreamer takes; 0 for a band
                           that is left out
    """
    n = there(rate)
    gains = tuple(gains[:n])
    if not any(gains):
        return (0.0,) * BANDS
    result = [0.0] * n
    left = list(gains)
    for turn in range(3):
        result = [max(-24.0, min(12.0, v + sum(
            a * b for (a, b) in zip(line, left))))
            for (v, line) in zip(result, undoing(rate))]
        left = [g - h for (g, h) in zip(gains, heard(
            result, middles(rate), rate))]
    return tuple(result) + (0.0,) * (BANDS - n)


def loudest(filters, rate=44100):
    """
        How much louder the loudest pitch gets
        @param filters as [float] => what the bands are set to
        @param rate as int => of the sound that plays
        @return float => dB, never less than 0
    """
    return max(0.0, max(heard(filters, points(rate), rate)))


def room(filters, rate=44100):
    """
        How far the whole is turned down first, so that nothing is cut off
        @param filters as [float]
        @param rate as int => of the sound that plays
        @return float => what a volume is multiplied by
    """
    most = loudest(filters, rate)
    if not any(abs(f) >= 0.01 for f in filters):
        return 1.0
    # A little more than the loudest pitch asks for: a filter also moves
    # the tops of a wave about. One that only takes away does so too, by
    # 1.4 dB at the worst with music made as loud as records are
    return 10 ** (-max(most + 1, 1.5) / 20)
