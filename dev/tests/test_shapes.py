#!/usr/bin/env python3
"""The sums behind the wall's shapes: does a click find the cover that is drawn there, does the picture come out?   python3 dev/tests/test_shapes.py"""
import os
import sys
import time
import unittest
from math import cos, pi, radians, sin, tan

sys.path.insert(1, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", ".."))
from lollypop.wall_shapes import (FIXED, LEAST, LOOSE, Sphere, Stones, around, at_side, cells_for, compose, looked_at, reach, seen_at, turned)  # noqa: E402

(W, H) = (1920, 1092)


class Shapes(unittest.TestCase):
    def test_a_sphere_holds_them_all(self):
        for n in (1, 57, 400, 1040, 2048):
            s = Sphere(n)
            self.assertGreaterEqual(len(s.places), max(n, 420))
            self.assertEqual(s.places[0], (0, 0))
            # nobody hangs over the neighbour
            for i in range(0, len(s.places), 7):
                (a, b) = s.places[i]
                for (c, d) in s.places[:i]:
                    dot = cos(b) * cos(d) * cos(a - c) + sin(b) * sin(d)
                    self.assertLess(dot, cos(s.step * .90))

    def test_the_place_under_the_mouse(self):
        s = Sphere(1040)
        focal = 1 / tan(radians(50) / 2)
        for (yaw, pitch, lean) in ((0, 0, (0, 0, 0)), (2.1, .6, (0, 0, 0)), (-1.3, -1.1, (.08, -.05, 0))):
            look = turned(yaw, pitch)
            (lon, lat) = looked_at(W / 2, H / 2, W, H, focal, look)
            self.assertAlmostEqual(cos(lon - yaw), 1, 6)
            self.assertAlmostEqual(lat, pitch, 6)
            seen = 0
            for (i, (lon, lat)) in enumerate(s.places):
                (x, y, far) = seen_at(lon, lat, W, H, focal, look, lean)
                if far > .1 and 0 < x < W and 0 < y < H:
                    seen += 1
                    self.assertEqual(s.at(*looked_at(x, y, W, H, focal, look, lean), .875), i)
            self.assertGreater(seen, 60)

    def test_the_letters_stand_like_the_signs_of_a_compass(self):
        """The phone's test, word for word: some letters with a hundred covers, some with one"""
        for many in ([90, 120, 100, 70, 40, 60, 50, 65, 25, 45, 70, 80, 110, 55, 30, 75, 3, 60, 130, 90, 9, 25, 35, 2, 8, 12], [3, 1, 4, 2, 1, 5], [1] * 26, [1, 73, 52, 52, 54, 29, 24, 32, 51, 14, 42, 37, 40, 97, 38, 19, 43, 32, 70, 49, 8, 175, 24, 3, 9, 13]):
            (at, signs) = (0, [])
            for n in many:
                signs.append((at, at + 1, at + 1 + n))
                at += n + 1
            s = Sphere(at)
            hangs = around(signs, s)
            self.assertEqual(set(hangs) - {-1}, set(range(at)))
            if at > LEAST:
                self.assertNotIn(-1, hangs)
            # Five rows are full, however few the covers; beyond them nothing hangs more than three times
            far = reach(hangs, s)
            self.assertGreater(far, 2.4 * s.step)
            counted = {}
            for ((a, b), cover) in zip(s.places, hangs):
                if abs(b) < far:
                    self.assertGreaterEqual(cover, 0)
                counted[cover] = counted.get(cover, 0) + (cover >= 0)
                if abs(b) > 2.6 * s.step:
                    self.assertLessEqual(counted[cover], max(3, sum(1 for ((x, y), c) in zip(s.places, hangs) if c == cover and abs(y) < 2.6 * s.step)))
            if at > LEAST:
                self.assertEqual(far, pi / 2)
                self.assertLessEqual(max(counted.values()), 3)
            lon = [a + 2 * pi if a < -1e-9 else a for (a, b) in s.places]
            places = [hangs.index(a) for (a, b, c) in signs]
            self.assertEqual(s.places[places[0]], (0, 0))
            for p in places:
                self.assertLess(abs(s.places[p][1]), 3.1 * s.step)
            for (a, b) in zip(places, places[1:]):
                self.assertGreater((lon[b] - lon[a] + pi) % (2 * pi) - pi, -2.1 * s.step)
            # And none looks empty: to its right, in the same row, hangs the first of its own
            for ((a, first, last), p) in zip(signs, places):
                row = sorted((r for r in range(len(hangs)) if abs(s.places[r][1] - s.places[p][1]) < 1e-6), key=lambda r: lon[r])
                self.assertEqual(hangs[row[(row.index(p) + 1) % len(row)]], first)
            for ((a, first, last), p) in zip(signs, places):
                near = min(min(abs(lon[r] - lon[p]), 2 * pi - abs(lon[r] - lon[p])) for (r, cover) in enumerate(hangs) if first <= cover < last)
                self.assertLess(near, 2.6 * s.step)

    def test_signs_that_only_the_sphere_shows(self):
        s = Sphere(505)
        signs = [(500 + n, n * 100, n * 100 + 100) for n in range(5)]
        stones = Stones(505, s, {}, {}, around(signs, s), [n * 100 for n in range(5)])
        self.assertEqual(len(stones.at_place), len(s.places))
        # Elsewhere a sign is out of sight, where its first cover hangs
        self.assertEqual(list(stones.fixed[stones.of[501][0] * FIXED:][:2]), [-101, -101])
        self.assertEqual(list(stones.fixed[stones.of[499][0] * FIXED:][:2]), [499, 500])
        # The covers may hang on shelves with thin letters, and here they are square: out of sight there, but not sideways
        stones.hang([1024 * (n // 100) + n % 100 + .25 for n in range(505)], {0, 500})
        self.assertEqual([stones.fixed[stones.of[n][0] * FIXED + 1] for n in (0, 1, 101, 500)], [-1.25, 2.25, 1026.25, -5121.25])
        self.assertEqual([stones.fixed[stones.of[n][0] * FIXED] for n in (0, 101)], [0, 101])

    def test_the_sideways_wall(self):
        self.assertEqual(at_side(10 + 96, 96, 5, 192, -10, 0, 57, .875), 0)
        self.assertEqual(at_side(96 + 192, 96 + 192 * 2, 5, 192, 0, 0, 57, .875), 7)
        self.assertIsNone(at_side(2, 96, 5, 192, 0, 0, 57, .875))
        self.assertIsNone(at_side(96 + 192 * 11, 96 + 192 * 4, 5, 192, 0, 0, 57, .875))

    def test_the_picture(self):
        # Grey covers from black to white must lay a slope from dark to light
        import random
        r = random.Random(1)
        shades = [r.randrange(256) for i in range(300)]
        covers = b"".join(bytes([v]) * 27 for v in shades)
        (across, down, cell) = cells_for(W, H, 60)
        self.assertGreaterEqual(across * cell, W)
        target = b"".join(bytes([int(255 * x / (across * 3))]) * 3 for y in range(down * 3) for x in range(across * 3))
        t = time.time()
        (chosen, colors) = compose(target, covers, across, down)
        took = time.time() - t
        off = sum(abs(shades[c] / 255 - colors[i][0]) for (i, c) in enumerate(chosen)) / len(chosen)
        alike = sum(chosen[i] == chosen[i + 1] for i in range(len(chosen) - 1) if (i + 1) % across)
        print("%d stones laid in %.2f s, off by %.3f, neighbours alike: %d" % (len(chosen), took, off, alike))
        self.assertLess(off, .04)
        self.assertLess(took, 1.5)
        self.assertLess(alike, 10)

    def test_stones(self):
        s = Sphere(57)
        after = {(x, y): ((x * 7 + y) % 57, (.5, .5, .5)) for x in range(40) for y in range(20)}
        a = Stones(57, s, {}, after)
        self.assertEqual(len(a.in_cell), 800)
        self.assertEqual(len(a.at_place), len(s.places))
        self.assertEqual(sum(len(x) for x in a.of), len(a))
        for (cell, stone) in list(a.in_cell.items())[::31]:
            self.assertEqual(a.loose[stone * LOOSE], after[cell][0])
        big = Stones(1040, Sphere(1040), after, after)
        self.assertEqual(sorted(x[0] for x in big.of), sorted(set(x[0] for x in big.of)))

    def test_stones_under_the_others(self):
        # The picture of before lies under the one that comes, while a window's edge was pulled: its stones in places and of a size of their own
        s = Sphere(57)
        after = {(x, y): ((x * 7 + y) % 57, (.5, .5, .5)) for x in range(40) for y in range(20)}
        under = [((x * 5 + y) % 57, x * 1.25 - 1.5, y * 1.25 - .5, (.2, .3, .4), 1.25) for x in range(32) for y in range(16)]
        (plain, both) = (Stones(57, s, after, after), Stones(57, s, {}, after, under=under))
        self.assertEqual(len(both), len(plain) + len(under))
        for (n, (cover, x, y, color, size)) in list(enumerate(under))[::37]:
            # First in the row: what is drawn later lies above
            one = both.one(n)
            self.assertEqual(one[FIXED], cover)
            self.assertEqual(tuple(one[4:8]), (x, y, x, y))
            # As large as it was, and gone when the new picture is whole
            self.assertEqual((one[11], one[15]), (1.25, 0))
            # Left of the window's edge it is no letter: the delay tells them apart, and it keeps them still while the others grow
            self.assertGreater(one[FIXED + 7], 2)
            self.assertLess(max(one[0], one[1]), 0)
        self.assertLess(min(x for (cover, x, y, color, size) in under), 0)
        for (i, (mine, theirs)) in enumerate(zip(both.of, plain.of)):
            # Each cover's own stones first, then those under them
            self.assertEqual([n - len(under) for n in mine[:len(theirs)]], theirs)
            self.assertEqual(len(mine) - len(theirs), sum(1 for u in under if u[0] == i))
        self.assertEqual({cell: n - len(under) for (cell, n) in both.in_cell.items()}, plain.in_cell)
        # The new ones grow out of nothing, each where it belongs
        for (cell, n) in list(both.in_cell.items())[::53]:
            one = both.one(n)
            self.assertEqual((tuple(one[4:8]), one[11], one[15]), ((*cell, *cell), 0, 1))

    def test_the_picture_needs_one_table(self):
        # Stones times covers, in numbers of four bytes: one such table, not three. With 2,048 covers on a large screen each of them is hundreds of megabytes
        import random
        import tracemalloc
        r = random.Random(2)
        (across, down, count) = (86, 53, 2048)
        covers = bytes(r.randrange(256) for i in range(count * 27))
        target = bytes(r.randrange(256) for i in range(across * down * 27))
        tracemalloc.start()
        compose(target, covers, across, down)
        most = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        table = across * down * count * 4
        print("%d stones and %d covers: %.0f MB at its highest, one table is %.0f MB" % (across * down, count, most / 1e6, table / 1e6))
        self.assertLess(most, table * 1.4)


if __name__ == "__main__":
    unittest.main(verbosity=0)
