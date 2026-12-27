"""Tests of the search, without a window: python3 dev/tests/test_search_index.py [a copy of lollypop.db]"""
import os
import sqlite3
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "lollypop"))
from search_index import SearchIndex, plain  # noqa: E402

LIBRARY = 1 << 1
SONGS = [(1, 10, LIBRARY, "Panic", "Forest Swords", "Compassion"),
         (2, 10, LIBRARY, "The Highest Flood", "Forest Swords", "Compassion"),
         (3, 11, LIBRARY, "Moth (Forest Swords Rework)", "Burial & Four Tet", "Unknown"),
         (4, 12, LIBRARY, "Deep Into The Forest", "Michael Nyman", "The Piano"),
         (5, 13, LIBRARY, "Rainforest", "Jesper Kyd", "Hitman"),
         (6, 14, LIBRARY, "Niemożliwe", "Kwiat Jabłoni", "Niemożliwe"),
         (7, 15, LIBRARY, "Ain't No Sunshine (Live)", "Elise LeGrow", "Ain't No Sunshine (Live)"),
         (8, 16, LIBRARY, "Lights Go Out", "Ömer Balık", "Lights Go Out"),
         (9, 17, 1 << 6, "Forest Swords from elsewhere", "Nobody", "Outside")]
ALBUMS = [(10, LIBRARY, "Compassion", "Forest Swords"), (12, LIBRARY, "The Piano", "Michael Nyman")]
ARTISTS = [(20, LIBRARY, "Forest Swords"), (21, LIBRARY, "Michael Nyman"), (22, LIBRARY, "jj")]


class Search(unittest.TestCase):
    def setUp(self):
        self.index = SearchIndex(SONGS, ALBUMS, ARTISTS)

    def songs(self, typed):
        return self.index.search(typed, LIBRARY)[2]

    def test_an_artists_own_songs_are_found_and_come_first(self):
        self.assertEqual(self.songs("forest swords"), [1, 2, 3])

    def test_artist_and_album_are_found_too(self):
        self.assertEqual(self.index.search("forest swords", LIBRARY)[:2], ([20], [10]))

    def test_a_word_is_found_from_its_beginning_only(self):
        self.assertEqual(self.songs("fores"), [1, 2, 3, 4])
        self.assertNotIn(5, self.songs("forest"))

    def test_words_may_come_from_title_and_artist_together(self):
        self.assertEqual(self.songs("panic forest"), [1])

    def test_accents_and_apostrophes_dont_matter(self):
        self.assertEqual(self.songs("jabloni"), [6])
        self.assertEqual(self.songs("omer balik"), [8])
        self.assertEqual(self.songs("aint no sun"), [7])
        self.assertEqual(self.songs("ain't no sun"), [7])

    def test_a_misspelt_artist_is_still_found(self):
        (artists, albums, songs, name) = self.index.search("forest sorts", LIBRARY)
        self.assertEqual((artists, songs, name), ([20], [1, 2, 3], "Forest Swords"))

    def test_nonsense_finds_nothing(self):
        for typed in ("zzzz", "qxqxqxqx", "", "  ", "(", "%"):
            self.assertEqual(self.index.search(typed, LIBRARY), ([], [], [], None), typed)

    def test_only_the_library_asked_for(self):
        self.assertNotIn(9, self.songs("forest"))

    def test_plain(self):
        self.assertEqual(plain("  Rêver — ØRE (feat. X)  "), " rever ore feat x ")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        db = sqlite3.connect("file:%s?mode=ro" % sys.argv.pop(1), uri=True)
        names = "(select group_concat(artists.name, ' ') from artists, %s_artists where %s_id=%ss.rowid and artists.rowid=artist_id)"
        t = time.perf_counter()
        index = SearchIndex(db.execute("select tracks.rowid, album_id, tracks.storage_type, tracks.name, %s, albums.name from tracks, albums where albums.rowid=album_id" % (names % (("track",) * 3))).fetchall(),
                            db.execute("select rowid, storage_type, name, %s from albums" % (names % (("album",) * 3))).fetchall(),
                            db.execute("select distinct artists.rowid, 2, artists.name from artists, album_artists where artist_id=artists.rowid").fetchall())
        print("the whole library read in %.0f ms" % (1000 * (time.perf_counter() - t)))
        for typed in ("forest swords", "forest", "forest sorts", "agnes ob", "a"):
            t = time.perf_counter()
            (artists, albums, songs, name) = index.search(typed, LIBRARY)
            print("%-14s %3d artists %3d albums %3d songs %s in %.1f ms" % (typed, len(artists), len(albums), len(songs), "as " + name if name else "", 1000 * (time.perf_counter() - t)))
    unittest.main(verbosity=1)
