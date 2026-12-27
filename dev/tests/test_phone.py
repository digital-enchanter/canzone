"""The sync with a phone, tried on a pretend phone: a folder that answers like adb. No real phone is touched.
   test_phone.py                      the tests
   test_phone.py --look <copy of lollypop.db>    what a first sync with the real phone would change; reads only"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, ROOT)
sys.modules.setdefault("lollypop", types.ModuleType("lollypop")).__path__ = [ROOT + "/lollypop"]
from lollypop.wall_phone import NoPhone, Phone, Songs, Sync, merge, words  # noqa: E402

M = "file:///home/x/Music/"
SONGS = ["Bonobo/Migration/05-Second Sun.mp3", "Worakls/Worakls - 54.mp3", "Tiko Tiko/Tiko Tiko - Against All Odds.mp3",
         "a.mp3", "b.mp3", "c.mp3", "d.mp3", "Zażółć gęślą [1].mp3", "Practice/scale.wav"]


class Pretend:
    """A folder that answers like a phone"""

    def __init__(self, root, card="3263-6131", songs=SONGS[:-1]):
        self.root = root
        self.scanned = []
        self.answer = b"List of devices attached\nABC123 device usb:1\n\n"
        os.makedirs(root + "/storage/emulated/0/Music")
        for s in songs:
            path = "%s/storage/%s/Music/%s" % (root, card, s)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()

    def __call__(self, args, data=None):
        if args[0] == "devices":
            return self.answer
        command = args[3]
        if command.startswith("getprop"):
            return b"Pretend 10\n"
        if command.startswith("content call"):
            self.scanned.append(command)
            return b"Result: Bundle[{}]\n"
        return subprocess.run(["sh", "-c", command.replace("/storage", self.root + "/storage")], input=data or b"", stdout=subprocess.PIPE).stdout

    def list(self, name, lines=None):
        path = "%s/storage/emulated/0/Music/%s.m3u" % (self.root, name)
        if lines is not None:
            with open(path, "w") as f:
                f.write("\n".join(["#EXTM3U"] + lines) + "\n")
        if not os.path.exists(path):
            return None
        with open(path) as f:
            return f.read().split("\n")[1:-1]


class PhoneTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.pretend = Pretend(self.dir.name + "/phone")
        self.phone = Phone(self.pretend)
        self.phone.find()
        self.songs = Songs([M + s.replace(" ", "%20").replace("[", "%5B").replace("]", "%5D") for s in SONGS], ["file:///home/x/Music"])
        self.keep = self.dir.name + "/keep"
        os.makedirs(self.keep)
        self.here = {}

    def tearDown(self):
        self.dir.cleanup()

    def sync(self):
        sync = Sync(self.phone, self.keep)
        changes = sync.run(self.here, self.songs)
        sync.write(changes)
        sync.done(changes)
        self.here.update(changes.here)
        return changes

    def paths(self, name):
        return [self.songs.path(u) for u in self.here[name]]

    def test_first_time(self):
        """The phone's list comes over, names changed since are found again and mended on the phone"""
        self.pretend.list("Work", ["../../../9C33-6BBD/Music/Bonobo/Migration/05-Second Sun.mp3", "../../../3263-6131/Music/Worakls - 54 (Official Video).mp3",
                                   "../Download/gone for ever.mp3", "../../../9C33-6BBD/Music/Tiko Tiko - Against All Odds.mp3", "../../../3263-6131/Music/Zażółć gęślą [1].mp3"])
        c = self.sync()
        self.assertEqual(self.paths("Work"), [SONGS[0], SONGS[1], SONGS[2], SONGS[7]])
        self.assertEqual(self.pretend.list("Work"), ["../../../3263-6131/Music/" + SONGS[0], "../../../3263-6131/Music/" + SONGS[1], "../Download/gone for ever.mp3",
                                                     "../../../3263-6131/Music/" + SONGS[2], "../../../3263-6131/Music/" + SONGS[7]])
        self.assertEqual((c.lost, c.mended), (1, 3))
        self.assertEqual(len(self.pretend.scanned), 1)
        kept = [os.path.join(d, f) for (d, x, fs) in os.walk(self.keep) for f in fs if f == "Work.m3u"]
        with open(kept[0]) as f:
            self.assertIn("9C33-6BBD", f.read())

    def test_a_name_with_spaces(self):
        self.pretend.list("Melodic electronic (it's mine)", ["../../../3263-6131/Music/a.mp3"])
        self.here["Two words"] = [M + "b.mp3"]
        self.sync()
        self.assertEqual(self.paths("Melodic electronic (it's mine)"), ["a.mp3"])
        self.assertEqual(self.pretend.list("Two words"), ["../../../3263-6131/Music/b.mp3"])

    def test_nothing_new_changes_nothing(self):
        self.pretend.list("Work", ["../../../3263-6131/Music/a.mp3"])
        self.sync()
        c = self.sync()
        self.assertEqual((c.here, c.there), ({}, {}))

    def test_both_sides_add_and_take_away(self):
        self.pretend.list("Work", ["../../../3263-6131/Music/%s.mp3" % x for x in "abc"])
        self.sync()
        self.here["Work"] = [M + "a.mp3", M + "c.mp3", M + "d.mp3"]                                  # here: b away, d new
        self.pretend.list("Work", ["../../../3263-6131/Music/%s" % x for x in ("b.mp3", "c.mp3", SONGS[1])])  # there: a away, Worakls new
        self.sync()
        self.assertEqual(self.paths("Work"), ["c.mp3", SONGS[1], "d.mp3"])
        self.assertEqual(self.pretend.list("Work"), ["../../../3263-6131/Music/%s" % x for x in ("c.mp3", SONGS[1], "d.mp3")])

    def test_a_new_list_goes_over(self):
        self.here["Sunday"] = [M + "a.mp3", M + "b.mp3"]
        self.sync()
        self.assertEqual(self.pretend.list("Sunday"), ["../../../3263-6131/Music/a.mp3", "../../../3263-6131/Music/b.mp3"])

    def test_a_list_put_away_stays_away_and_nothing_is_deleted(self):
        self.pretend.list("Old", ["../../../3263-6131/Music/a.mp3"])
        self.sync()
        del self.here["Old"]
        for i in range(2):
            c = self.sync()
            self.assertNotIn("Old", self.here)
            self.assertEqual(self.pretend.list("Old"), ["../../../3263-6131/Music/a.mp3"])
            self.assertEqual(c.gone, ["Old"])

    def test_songs_that_are_not_on_the_phone(self):
        scale = M + "Practice/scale.wav"
        self.here["Mix"] = [M + "a.mp3", scale]
        self.assertEqual(self.sync().late, 1)
        self.assertEqual(self.pretend.list("Mix"), ["../../../3263-6131/Music/a.mp3"])
        self.sync()
        self.assertEqual(self.here["Mix"], [M + "a.mp3", scale])
        os.makedirs(self.pretend.root + "/storage/3263-6131/Music/Practice")                          # the day it gets there
        open(self.pretend.root + "/storage/3263-6131/Music/Practice/scale.wav", "w").close()
        self.assertEqual(self.sync().late, 0)
        self.assertEqual(len(self.pretend.list("Mix")), 2)

    def test_a_song_renamed_here_later(self):
        self.pretend.list("Work", ["../../../3263-6131/Music/a.mp3", "../../../3263-6131/Music/b.mp3"])
        self.sync()
        os.rename(self.pretend.root + "/storage/3263-6131/Music/a.mp3", self.pretend.root + "/storage/3263-6131/Music/Bonobo/a.mp3")
        self.songs = Songs([M + s for s in ("Bonobo/a.mp3", "b.mp3")], ["file:///home/x/Music"])
        self.sync()
        self.assertEqual(self.paths("Work"), ["Bonobo/a.mp3", "b.mp3"])
        self.assertEqual(self.pretend.list("Work")[0], "../../../3263-6131/Music/Bonobo/a.mp3")

    def test_the_same_song_twice(self):
        self.pretend.list("Work", ["../../../3263-6131/Music/a.mp3", "../../../3263-6131/Music/b.mp3", "../../../3263-6131/Music/a.mp3"])
        self.sync()
        self.assertEqual(self.paths("Work"), ["a.mp3", "b.mp3"])
        self.assertEqual(len(self.pretend.list("Work")), 3)

    def test_songs_inside_the_phone(self):
        os.rename(self.pretend.root + "/storage/3263-6131/Music/a.mp3", self.pretend.root + "/storage/emulated/0/Music/a.mp3")
        self.here["In"] = [M + "a.mp3"]
        self.sync()
        self.assertEqual(self.pretend.list("In"), ["a.mp3"])

    def test_no_phone(self):
        for (answer, word) in ((b"List of devices attached\n\n", "Plug"), (b"List of devices attached\nABC unauthorized usb:1\n", "trust")):
            self.pretend.answer = answer
            with self.assertRaises(NoPhone) as e:
                self.phone.find()
            self.assertIn(word, str(e.exception))

    def test_words(self):
        self.assertEqual(words("Worakls - 54 (Official Video).mp3"), words("Worakls - 54.mp3"))
        self.assertEqual(words("05-Second Sun.mp3"), words("Second Sun.flac"))
        self.assertEqual(words("spotifydown.com - HUMAN.mp3"), words("HUMAN.mp3"))
        self.assertNotEqual(words("Lion (Remix).mp3"), words("Lion.mp3"))
        self.assertEqual(merge(None, ["a", "x"], ["b", "a"]), ["b", "a", "x"])


def look(db):
    """What a first sync would change, read only"""
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    uris = [u for (u,) in con.execute("SELECT uri FROM tracks")]
    phone = Phone()
    phone.find()
    songs = Songs(uris, ["file://" + os.path.expanduser("~/Music")])
    stars = [u for (u,) in con.execute("SELECT uri FROM tracks WHERE loved & 2")]
    with tempfile.TemporaryDirectory() as t:
        c = Sync(phone, t).run({"Stars": stars}, songs)
    print(phone.name)
    for name in c.base:
        before = len([x for x in c.before.get(name, []) if not x.startswith("#")])
        print("%-20s phone had %3d lines, laptop gets %3d songs, %2d not here; the phone's file %s" % (
            name, before, len(c.here.get(name, stars if name == "Stars" else [])), len(c.unknown.get(name, [])), "changes" if name in c.there else "stays"))
    print("mended lines:", c.mended, "not on the phone yet:", c.late)
    for (name, lines) in c.unknown.items():
        for line in lines:
            print("   not here:", name, "|", line[-90:])


class Careful(unittest.TestCase):
    """What an auditor made happen on 27 Dec 2026: stars gone because a phone wasn't the phone it was"""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(self.dir + "/keep")
        self.songs = Songs([M + s for s in ("a.mp3", "b.mp3", "c.mp3", "Band A/01 Intro.mp3", "Band B/01 Intro.mp3")], ["file:///home/x/Music"])

    def phone(self, name, serial):
        pretend = Pretend("%s/%s" % (self.dir, name))
        phone = Phone(lambda args, data=None: ("List of devices attached\n%s device product:x\n" % serial).encode() if args[:1] == ["devices"] else pretend(args, data) if data is not None else pretend(args))
        phone.find()
        return (pretend, phone)

    def test_another_phone_takes_nothing(self):
        here = {"Stars": [M + "a.mp3", M + "b.mp3"], "Work": [M + "c.mp3"]}
        (one, phone) = self.phone("one", "AAA")
        s = Sync(phone, self.dir + "/keep")
        c = s.run(here, self.songs)
        self.assertTrue(c.first)
        s.write(c)
        s.done(c)
        (two, other) = self.phone("two", "BBB")
        s = Sync(other, self.dir + "/keep")
        c = s.run(here, self.songs)
        self.assertEqual((c.first, c.taken, c.here), (True, 0, {}))
        # and the first one is known again
        s = Sync(phone, self.dir + "/keep")
        self.assertFalse(s.run(here, self.songs).first)

    def test_an_emptied_list_is_asked_about(self):
        here = {"Stars": [M + "a.mp3", M + "b.mp3"]}
        (one, phone) = self.phone("one", "AAA")
        s = Sync(phone, self.dir + "/keep")
        c = s.run(here, self.songs)
        s.write(c)
        s.done(c)
        one.list("Stars", [])
        c = Sync(phone, self.dir + "/keep").run(here, self.songs)
        self.assertEqual(c.emptied, ["Stars"])

    def test_a_pretend_phone_is_nobodys(self):
        phone = Phone(lambda args, data=None: b"List of devices attached\nemulator-5554 device product:x\n")
        self.assertRaises(NoPhone, phone.find)

    def test_one_name_two_songs(self):
        self.assertIsNone(self.songs.uri("Somebody Else/01 Intro.mp3"))
        self.assertEqual(self.songs.uri("Band B/01 Intro.mp3"), M + "Band B/01 Intro.mp3")
        self.assertEqual(self.songs.uri("Elsewhere/a.mp3"), M + "a.mp3")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--look":
        look(sys.argv[2])
    else:
        unittest.main(verbosity=1)
