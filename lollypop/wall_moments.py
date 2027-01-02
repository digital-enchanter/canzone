# This file is part of our own version of Lollypop, started 26 Dec 2026.
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.
"""
    Choosing a moment on the line when the white mark stays in the middle and
    the songs are pulled under it. The phone has the same rules, in its
    core/Moments.kt, and the same tests. A song is anything with x, where it
    begins, and seconds, how long it is; the line is a list of them in order
"""


def moment_at(x, line):
    """
        What lies there. Beyond the ends it is the beginning of the first or
        the end of the last
        @param x as float => seconds
        @param line as [Piece]
        @return (Piece, float)/None => and how far into it
    """
    if not line:
        return None
    if x < line[0].x:
        return (line[0], 0)
    for piece in line:
        if piece.x <= x < piece.x + piece.seconds:
            return (piece, x - piece.x)
    return (line[-1], max(0, line[-1].seconds - 1))


def held_at(x, line, near):
    """
        Pulled under the mark, the beginning of each song holds on to it
        @param x as float => seconds
        @param line as [Piece]
        @param near as float => so many seconds before and after it
        @return float
    """
    if not line:
        return x
    start = min(line, key=lambda p: abs(p.x - x))
    if abs(start.x - x) <= near:
        return start.x
    last = line[-1].x + line[-1].seconds - 1
    return max(line[0].x, min(x, max(line[0].x, last)))


def beside_mark(first, last, words, mark, near):
    """
        Where the words on the song that plays stand while the white mark
        runs through it. Where there is room enough they step aside: behind
        the mark, and once it has gone by, in their place before it. In a
        song too short for that they stay, whole, and the mark leaves them out
        @param first as float => where they stand if nothing comes near
        @param last as float => where their room ends
        @param words as float => how long they are
        @param mark as float
        @param near as float => so much room the mark gets on both sides
        @return (float, bool) => where they stand; whether it leaves them out
    """
    if mark + near <= first or mark - near >= min(first + words, last):
        return (first, False)
    if last - first >= 2 * (words + near):
        return (mark + near, False)
    return (first, True)


def flicked_to(start, to, line, near):
    """
        Where a flick ends that would run from one place to another: if it
        leaves the song, at the beginning of a song, whichever is nearer;
        within the song just there, unless its beginning is as near as `near`
        @param start as float => seconds
        @param to as float => seconds
        @param line as [Piece]
        @param near as float => seconds
        @return float
    """
    there = held_at(to, line, near)
    (a, b) = (moment_at(there, line), moment_at(start, line))
    if a is not None and b is not None and a[0] is b[0]:
        return there
    return held_at(to, line, float("inf"))
