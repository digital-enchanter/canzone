#!/usr/bin/env python3
"""Orders and the tiles between the covers: only sums. The phone's LibraryTest.kt says the same."""
import importlib.util
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))) + "/lollypop"
sys.modules.setdefault("lollypop", types.ModuleType("lollypop")).__path__ = [HERE]


def load(name):
    spec = importlib.util.spec_from_file_location("lollypop." + name, "%s/%s.py" % (HERE, name))
    module = importlib.util.module_from_spec(spec)
    sys.modules["lollypop." + name] = module
    spec.loader.exec_module(module)
    return module


load("search_index")
O = load("wall_order")


class T:
    def __init__(self, name, artists="", year=0, date=0, count=1, kind="album"):
        (self.name, self.artists, self.year, self.date, self.count, self.kind) = (name, artists, year, date, count, kind)
        self.key = kind[0] + name
        self.is_music = kind in ("album", "song")


WALL = [T("Isles", "Bicep", 2021, 1_700_100_000), T("Czarne s\u0142o\u0144ca", "KULT", 0, 1_700_300_000), T("A\u011flama Kerida", "Omer Bal\u0131k", 0, 1_700_200_000), T("Summer", "Various Artists", 2010, 1_600_000_000), T("no idea", "", 0, 1_500_000_000),
        T("Changes", "2Pac"), T("Burn Out", "The Cinematic Orchestra"), T("Jammin", "\u0141\u0105ki \u0141an"), T("One", "\u00c6on"), T("\u00bf?"), T("\u0413\u0440\u0443\u043f\u043f\u0430 \u043a\u0440\u043e\u0432\u0438", "\u041a\u0438\u043d\u043e")]
date = lambda t: t.date


def said(tiles, order, much=lambda t: t.count):
    out = O.marked(O.arrange(tiles, order, date), lambda t: O.head_of(t, order, date, much), lambda head, behind: "[%s] %d" % (head, len(behind)))
    return [t if isinstance(t, str) else O.name_of(t) for t in out]


class OrderTest(unittest.TestCase):
    def test_the_alphabet_with_numbers_first_and_signs_last(self):
        az = said(WALL, O.AZ)
        self.assertEqual(az, ["[0\u20139] 1", "2Pac", "[A] 1", "\u00c6on", "[B] 1", "Bicep", "[C] 1", "The Cinematic Orchestra", "[K] 1", "KULT", "[L] 1", "\u0141\u0105ki \u0141an", "[N] 1", "no idea", "[O] 1", "Omer Bal\u0131k",
                              "[V] 1", "Various Artists", "[\u041a] 1", "\u041a\u0438\u043d\u043e", "[&] 1", "\u00bf?"])
        za = said(WALL, O.ZA)
        self.assertEqual([t for t in za if t[0] != "["], [t for t in az if t[0] != "["][::-1])

    def test_dates_turn_round_exactly(self):
        new = O.arrange(WALL, O.NEWEST, date)
        self.assertEqual([t.key for t in O.arrange(WALL, O.OLDEST, date)], [t.key for t in new][::-1])
        self.assertEqual(said(WALL[:5], O.OLDEST)[:4], ["[Jul 2017] 1", "no idea", "[Sep 2020] 1", "Various Artists"])

    def test_months_are_the_calendars(self):
        for (seconds, says) in ((1_798_391_597, "Dec 2026"), (951_782_400, "Feb 2000"), (951_868_800, "Mar 2000"), (1_704_067_200, "Jan 2024"), (1_704_067_199, "Dec 2023"), (0, "&"), (None, "&")):
            self.assertEqual(O.month_of(seconds), says)

    def test_heaps(self):
        artists = [T("Kult", count=140, kind="artist"), T("Bicep", count=21, kind="artist"), T("Lorn", count=20, kind="artist"), T("Anna", count=1, kind="artist")]
        self.assertEqual(said(artists, O.MOST), ["[100+] 1", "Kult", "[20+] 2", "Bicep", "Lorn", "[1] 1", "Anna"])

    def test_an_artists_records_stand_together_by_year(self):
        some = [T("Isles", "Bicep", 2021), T("Bicep", "Bicep", 2017), T("Zoo", "Anna", 2000)]
        self.assertEqual([t.name for t in O.arrange(some, O.AZ, date)], ["Zoo", "Bicep", "Isles"])

    def test_what_the_other_shapes_show(self):
        def wall(**letters):
            out = []
            for (letter, many) in letters.items():
                out += [T(letter, kind="mark")] + [T("%s%d" % (letter, n)) for n in range(many)]
            return out
        page = wall(A=3, B=1, C=2)
        self.assertEqual(O.signs_of(page, (), 100), (list(range(9)), [(0, 1, 4), (4, 5, 6), (6, 7, 9)]))
        # Too many for the chip: no letter goes missing, each gives up a part of its own
        page = wall(A=1000, B=1, C=1200, Z=7)
        (shown, signs) = O.signs_of(page, (), 1500)
        self.assertLessEqual(len(shown), 1500)
        self.assertGreater(len(shown), 1490)
        self.assertEqual([page[shown[at]].name for (at, a, b) in signs], list("ABCZ"))
        self.assertTrue(all(page[shown[i]].name[0] == page[shown[at]].name for (at, a, b) in signs for i in range(a, b)))
        self.assertEqual(len(set(shown)), len(shown))
        # A wall by date has none: they come after all the covers
        (covers, marks) = O.apart(wall(Dec=300, Nov=200, Oct=9))
        self.assertEqual((len(covers), [(m.name, at) for (m, at) in marks]), (509, [("Dec", 0), ("Nov", 300), ("Oct", 500)]))
        places = [at for (m, at) in marks]
        self.assertEqual(O.signs_of(covers, places, 2000), (list(range(509)), [(509, 0, 300), (510, 300, 500), (511, 500, 509)]))
        self.assertEqual(O.signs_of(covers, places, 400), (list(range(398)), [(398, 0, 300), (399, 300, 398)]))
        self.assertEqual(O.signs_of(covers, range(0, 500, 10), 2000), (list(range(509)), []))
        self.assertEqual(O.signs_of([], (), 2000), ([], []))
        # A letter for nearly every cover, as with names in Chinese, would leave no room for any: then the covers alone
        many = []
        for n in range(2100):
            many += [T(chr(0x4e00 + n), kind="mark"), T(chr(0x4e00 + n) + "1")]
        (shown, signs) = O.signs_of(many, (), 2048)
        self.assertEqual((len(shown), signs), (2048, []))
        self.assertTrue(all(many[i].kind != "mark" for i in shown))


if __name__ == "__main__":
    unittest.main()
