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

import cairo
import gi
for (name, version) in (("Gtk", "3.0"), ("Gst", "1.0"), ("GstAudio", "1.0"),
                        ("GstPbutils", "1.0"), ("Handy", "1"),
                        ("PangoCairo", "1.0")):
    gi.require_version(name, version)
from gi.repository import (  # noqa: E402
    Gdk, Gio, GLib, GObject, Gst, GstAudio, GstPbutils, Gtk, Handy,
    PangoCairo)

from os import listdir, path  # noqa: E402
from queue import Queue  # noqa: E402
from threading import Thread  # noqa: E402
from unicodedata import category  # noqa: E402

from lollypop.define import App, GstPlayFlags  # noqa: E402
from lollypop.logger import Logger  # noqa: E402
from lollypop.surround import (  # noqa: E402
    Feeder, prefer_sturdy_decoder, surround_for)
from lollypop.wall_accent import accent  # noqa: E402
from lollypop.wall_theme import (  # noqa: E402
    CSS, IDENTITY, NAME, TEXT2, colours, disc, ease, laid, ms, now, rgb,
    write)

"""
    One sound by itself. A file somebody opens that isn't one of the
    library's songs, from a folder of downloads perhaps, and perhaps no song
    at all but something somebody recorded, gets a small window of its own:
    its picture, its name, one line, one button, and that is all (asked for
    on 1 Jan 2027). Without a picture it shows the shape of its sound.
    It plays with a player of its own. Nothing that was lined up is touched:
    the music pauses softly and goes on when the window is closed. Nothing
    is written down anywhere.
    The design: design/single-2027-01-02/spec.md
"""

WIDE = 360        # the window
EDGE = 24         # from its edge to the picture, and to everything below
SIDE = WIDE - 2 * EDGE
BARS = 48         # the upright bars a sound's shape is made of
BAR = 3           # px one of them is wide
ROUND = 34        # the button's radius, and the closing cross's
CROSS = 16
HOLD = 22         # px above and below the line that still take hold of it
RISE = 6          # px the card comes up while it fades in
COME_MS = 220
TURN_MS = 200     # from one file's picture to the next
GROW_MS = 260     # a bar from a dot to its height
FADE_MS = 180     # the button and the cross, coming and going
REST = 2000       # ms the button stays when nothing moves
SOFT_MS = 280     # the music going quiet, and coming back
STEP = 10000      # ms an arrow key goes
WAIT_MS = 250     # so long the window waits for what the file says of itself
PICTURES = ("cover", "folder", "front")
LARGEST = 32 << 20   # bytes of a picture inside a file; more is no cover
MOST = 40000000      # and dots of it once it is unpacked
SIGNS = 300          # of a name; nobody reads more, and a tag can hold a book


def speaker():
    """
        Where the sound goes. None: wherever the desktop sends sound. A
        test plays into nothing (dev/clock.py)
        @return Gst.Element/None
    """
    return None


def is_strange(uris):
    """
        True if all of these are files, and none of them belongs to the
        library or lies in a music folder: then they are shown by
        themselves. A file that isn't there counts too, so that somebody
        is told
        @param uris as [str]
        @return bool
    """
    roots = [uri.rstrip("/") + "/" for uri in App().settings.get_music_uris()]
    for uri in uris:
        if not uri.startswith("file:/") or uri.startswith(tuple(roots)) or\
                App().tracks.get_id_by_uri(uri) is not None or\
                path.isdir(Gio.File.new_for_uri(uri).get_path() or ""):
            return False
    return bool(uris)


def ours(uri):
    """
        The address the library has for a file that somebody reached by
        another way: through a link in another folder, or through a music
        folder that has a second name. Every other address as it is
        @param uri as str
        @return str
    """
    place = Gio.File.new_for_uri(uri).get_path()
    if not uri.startswith("file:/") or place is None or\
            App().tracks.get_id_by_uri(uri) is not None:
        return uri
    real = path.realpath(place)
    for root in App().settings.get_music_uris():
        folder = Gio.File.new_for_uri(root).get_path()
        inside = path.realpath(folder).rstrip("/") + "/" if folder else None
        if inside is not None and real.startswith(inside):
            return GLib.filename_to_uri(
                path.join(folder, real[len(inside):]))
    return uri


def heights(levels):
    """
        How high a bar stands for how loud the sound is there: from 0, a
        dot, to 1. Twice as loud to the ear is not twice the numbers, so
        quiet speech keeps a shape and loud music isn't one block
        @param levels as [float] => what was measured there, 0 to 1
        @return float
    """
    if not levels:
        return 0.0
    mean = (sum(v * v for v in levels) / len(levels)) ** 0.5
    return 0.0 if mean < 0.0015 else min(1.0, 1.3 * mean ** 0.55)


def tidy(text):
    """
        A name as one line: what a file says of itself can have line
        breaks in it, tabs, a bell, and no end
        @param text as str
        @return str
    """
    return " ".join("".join(
        " " if category(sign) in ("Cc", "Zl", "Zp") else sign
        for sign in text[:4 * SIGNS]).split())[:SIGNS]


def is_too_wide(picture):
    """
        True if a picture would take more room unpacked than any cover
        does: a few bytes can say they are a wall of dots, and a file from
        anywhere isn't to fill the computer's memory. Its first bytes tell
        @param picture as str/GLib.Bytes => a path, or what is in the file
        @return bool
    """
    from io import BytesIO
    from PIL import Image
    try:
        with Image.open(picture if isinstance(picture, str)
                        else BytesIO(picture.get_data())) as image:
            (wide, high) = image.size
            # A photograph is unpacked at an eighth of its size, unless it
            # was made for a printer (read_picture)
            part = 64 if image.format == "JPEG" and\
                image.mode in ("RGB", "L") else 1
            return wide * high / part > MOST
    except Exception:
        # No picture that anybody knows
        return True


def is_file(uri):
    """
        False for what has a name among the files and is none: a pipe, a
        device. Whoever opens one of these may wait for ever, and the whole
        program with it. A file that isn't there is asked for all the same,
        so that somebody is told
        @param uri as str
        @return bool
    """
    place = Gio.File.new_for_uri(uri).get_path()
    return place is None or path.isfile(place) or not path.exists(place)


class One:
    """
        What is known of one file
    """
    __slots__ = ("uri", "name", "who", "record", "duration", "cover",
                 "ground", "bars", "since", "is_read", "read_at")

    def __init__(self, uri):
        """
            Init with what its address says
            @param uri as str
        """
        from lollypop.collection_scanner import name_of
        from lollypop.wall_library import names_of
        self.uri = uri
        (self.name, self.who) = names_of(tidy(name_of(uri)), "")
        self.record = self.name
        self.duration = 0
        self.cover = self.ground = None
        # Its shape: for each bar how high, and since when it is known
        self.bars = [None] * BARS
        self.since = [0] * BARS
        # Once the file has said what it is, its picture comes
        self.is_read = False
        self.read_at = 0


def read(uri, side, high, scale):
    """
        What a file says of itself: its name, who plays, how long it is, and
        its picture. Beside the window's own work, and nothing of it is kept
        anywhere
        @param uri as str
        @param side as int => px the picture will be
        @param high as int => px the window is high
        @param scale as int
        @return {}
        @thread safe
    """
    from lollypop import wall_tags
    from lollypop.artwork_album import without_bars
    from lollypop.artwork_manager import read_picture
    from lollypop.collection_scanner import name_of
    from lollypop.tagreader import Discoverer, TagReader
    from lollypop.wall_library import names_of
    from lollypop.wall_pictures import blurred, from_pixbuf, to_pixbuf
    found = {"duration": 0, "cover": None, "ground": None, "when": ""}
    place = Gio.File.new_for_uri(uri).get_path() or ""
    tags = None
    try:
        made = GLib.DateTime.new_from_unix_local(int(path.getmtime(place)))
        found["when"] = made.format("%-d %B %Y, %H:%M")
    except (OSError, TypeError):
        pass
    try:
        if is_file(uri):
            info = Discoverer().get_info(uri)
            tags = info.get_tags()
            found["duration"] = int(info.get_duration() / 1000000)
    except GLib.Error:
        # Nothing that can be played, or nothing at all: the player says so
        pass
    reader = TagReader()
    (title, artists) = (reader.get_title(tags, name_of(uri)),
                        reader.get_artists(tags) if tags else "")
    album = reader.get_album_name(tags)
    more = wall_tags.read(uri) if tags and (
        wall_tags.is_better(uri) or not reader.has_title(tags)) else {}
    title = more.get("title", [title])[0]
    artists = ";".join(more.get("artists", [artists]))
    album = more.get("album", [album])[0]
    (found["name"], who) = names_of(tidy(title), tidy(", ".join(
        a for a in artists.split(";") if a)))
    # Who plays; and where the file names nobody, when it was made
    found["who"] = who or found["when"]
    found["record"] = found["name"] if album in ("", "Unknown")\
        else tidy(album)
    try:
        picture = None
        if tags is not None:
            for name in ("image", "preview-image"):
                (exists, sample) = tags.get_sample_index(name, 0)
                if exists:
                    break
            if exists and sample.get_buffer().get_size() <= LARGEST:
                buffer = sample.get_buffer()
                (exists, mapped) = buffer.map(Gst.MapFlags.READ)
                if exists:
                    picture = GLib.Bytes.new(mapped.data)
                    # Mapped it would stay in memory for good
                    buffer.unmap(mapped)
        if picture is None and path.isdir(path.dirname(place)):
            # One that lies beside it, as a record's folder has it
            beside = {name.lower(): name
                      for name in sorted(listdir(path.dirname(place)))}
            for name in ("%s.%s" % (n, e) for n in PICTURES
                         for e in ("jpg", "jpeg", "png")):
                there = path.join(path.dirname(place), beside.get(name, "/"))
                if name in beside and path.getsize(there) <= LARGEST:
                    picture = there
                    break
        if picture is not None and not is_too_wide(picture):
            wanted = side * scale
            pixbuf = without_bars(read_picture(picture, wanted, wanted))
            cover = from_pixbuf(pixbuf)
            edge = min(cover.size)
            (left, top) = ((cover.size[0] - edge) // 2,
                           (cover.size[1] - edge) // 2)
            cover = cover.crop((left, top, left + edge, top + edge))
            found["ground"] = to_pixbuf(blurred(cover, WIDE, high).resize(
                (WIDE * scale, high * scale)))
            if edge > wanted:
                from PIL import Image
                cover = cover.resize((wanted, wanted), Image.LANCZOS)
            found["cover"] = to_pixbuf(cover)
    except Exception as e:
        Logger.warning("wall_single.read(): %s: %s", uri, e)
    return found


class Reader:
    """
        Reads one file after the other, in a thread of its own that stays:
        GStreamer's reader of tags is never quite freed, so there is one
    """

    def __init__(self):
        self.__asked = Queue()
        self.__thread = None

    def ask(self, done, *what):
        """
            Read, and hand over what was found
            @param done as callable => ({}), in the window's own thread
            @param what => see read()
        """
        if self.__thread is None:
            self.__thread = Thread(target=self.__work, daemon=True)
            self.__thread.start()
        self.__asked.put((done, what))

    def __work(self):
        while True:
            (done, what) = self.__asked.get()
            # Only the newest: whoever goes through twenty files doesn't
            # wait at the last one until the others are read
            while not self.__asked.empty():
                (done, what) = self.__asked.get()
            try:
                found = read(*what)
            except Exception as e:
                Logger.warning("wall_single.Reader: %s: %s", what[0], e)
                found = {}
            GLib.idle_add(done, found)


def player(uri, sink):
    """
        A playbin for one file, with all the large player knows about
        surround sound wrapped as plain sound, whose decoder must not be
        GStreamer's own (surround.py)
        @param uri as str
        @param sink as Gst.Element/None
        @return Gst.Element
    """
    prefer_sturdy_decoder()
    playbin = Gst.ElementFactory.make("playbin", None)
    playbin.set_property("flags", playbin.get_property("flags") & ~(
        GstPlayFlags.GST_PLAY_FLAG_VIDEO | GstPlayFlags.GST_PLAY_FLAG_TEXT))
    if sink is not None:
        playbin.set_property("audio-sink", sink)
    surround = surround_for(uri)
    if surround is None:
        playbin.set_property("uri", uri)
    else:
        def on_source(playbin, source):
            if source.get_factory().get_name() == "appsrc":
                source.lollypop_feeder = Feeder(source, *surround)
        playbin.connect("source-setup", on_source)
        playbin.set_property("uri", "appsrc://")
    return playbin


class Sound(GObject.Object):
    """
        Plays one file, and only that: at its end it stays there and waits
    """
    __gsignals__ = {
        # It plays, stands still, has ended or can't be played
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, uri, loudness):
        """
            Begin to play
            @param uri as str
            @param loudness as float => the large player's
        """
        GObject.Object.__init__(self)
        self.__uri = uri
        self.__wanted = True
        self.__has_ended = False
        self.__failure = None
        self.__missing = None
        self.__length = 0
        self.__place = 0
        self.__back = 0
        self.__loudness = loudness
        self.__bin = self.__bus = None
        self.__open()

    def close(self):
        """
            Be silent, and let everything go
        """
        if self.__bin is None:
            return
        for number in self.__heard:
            self.__bus.disconnect(number)
        self.__bus.remove_signal_watch()
        self.__bin.set_state(Gst.State.NULL)
        self.__bin = self.__bus = None
        self.__wanted = False

    def __open(self):
        """
            A player for the file, and it begins
        """
        if not is_file(self.__uri):
            (self.__failure, self.__wanted) = ("This file can't be played.",
                                               False)
            return
        self.__bin = player(self.__uri, speaker())
        self.set_loudness(self.__loudness)
        self.__bus = self.__bin.get_bus()
        self.__bus.add_signal_watch()
        self.__heard = [self.__bus.connect("message::" + name, method)
                        for (name, method) in (
                            ("error", self.__on_error),
                            ("eos", self.__on_end),
                            ("element", self.__on_element),
                            ("stream-start", self.__on_start))]
        self.__bin.set_state(Gst.State.PLAYING)

    def play(self):
        """
            Go on; from the beginning if it had ended, or couldn't be played
        """
        if self.__bin is None or self.__wanted and not self.__has_ended and\
                self.__failure is None:
            return
        if self.__failure is not None:
            # With a new player: one that failed says nothing the second
            # time. A file that came back plays
            self.close()
            (self.__failure, self.__missing) = (None, None)
            self.__wanted = True
            self.__open()
            self.emit("changed")
            return
        if self.__has_ended:
            # Through the very beginning: a file that is gone by now is
            # found out
            self.__bin.set_state(Gst.State.NULL)
            self.__has_ended = False
        self.__wanted = True
        self.__bin.set_state(Gst.State.PLAYING)
        (back, self.__back) = (self.__back, 0)
        if back:
            # The sound had gone away: on, where it was
            self.__bin.get_state(Gst.SECOND)
            self.seek(back)
        self.emit("changed")

    def pause(self):
        """
            Stand still
        """
        if self.__bin is None or not self.is_playing:
            return
        self.__wanted = False
        self.__bin.set_state(Gst.State.PAUSED)
        self.emit("changed")

    def seek(self, position):
        """
            Go to a place
            @param position as float (ms)
        """
        if self.__bin is None or self.__failure is not None:
            return
        position = max(0, min(position, self.duration - 200))
        if self.__has_ended:
            # It waits there, at the place somebody chose
            self.__has_ended = False
            self.__bin.set_state(Gst.State.PAUSED)
            self.__bin.get_state(Gst.SECOND)
        self.__bin.seek_simple(
            Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
            int(position) * 1000000)
        self.__place = position
        self.emit("changed")

    def set_loudness(self, loudness):
        """
            As loud as the large player is
            @param loudness as float => 0 to 1
        """
        self.__loudness = loudness
        if self.__bin is not None:
            self.__bin.set_volume(GstAudio.StreamVolumeFormat.CUBIC,
                                  min(1, max(0, loudness)))

    def expect(self, duration):
        """
            How long the file is said to be, for one whose player can't tell
            @param duration as int (ms)
        """
        self.__length = self.__length or duration

    @property
    def is_playing(self):
        """
            True if it plays, or is about to
            @return bool
        """
        return self.__wanted and not self.__has_ended and\
            self.__failure is None

    @property
    def has_ended(self):
        """
            True if it has played to its end, and waits there
            @return bool
        """
        return self.__has_ended

    @property
    def failure(self):
        """
            Why it can't be played, in one sentence
            @return str/None
        """
        return self.__failure

    @property
    def duration(self):
        """
            How long it is
            @return int (ms)
        """
        if self.__bin is not None and self.__failure is None:
            (known, length) = self.__bin.query_duration(Gst.Format.TIME)
            if known and length > 0:
                self.__length = length // 1000000
        return self.__length

    @property
    def position(self):
        """
            How far it is
            @return float (ms)
        """
        if self.__has_ended:
            return self.duration
        if self.__bin is not None and self.__failure is None:
            (known, place) = self.__bin.query_position(Gst.Format.TIME)
            if known:
                self.__place = place / 1000000
        return self.__place

    def __on_start(self, bus, message):
        if self.__bin.get_property("n-audio") == 0:
            # A film without sound, a picture: nothing to hear
            self.__fail("This file has no sound in it.")

    def __on_element(self, bus, message):
        if GstPbutils.is_missing_plugin_message(message):
            self.__missing = \
                GstPbutils.missing_plugin_message_get_description(message)

    def __on_error(self, bus, message):
        (error, debug) = message.parse_error()
        Logger.warning("Sound::__on_error(): %s, %s", error.message, debug)
        source = message.src
        place = Gio.File.new_for_uri(self.__uri).get_path()
        if isinstance(source, Gst.Element) and source.numsinkpads and\
                not source.numsrcpads:
            # The sound's end, a speaker that is gone: it waits where it was
            self.__place = self.__back = self.position
            self.__wanted = False
            self.__bin.set_state(Gst.State.NULL)
            self.emit("changed")
        elif place is None or not path.exists(place):
            self.__fail("This file isn't there.")
        elif self.__bin.get_property("n-audio") == 0 and\
                self.__bin.get_property("n-video") > 0:
            # A film without sound, a photograph
            self.__fail("This file has no sound in it.")
        elif self.__missing:
            self.__fail("This computer lacks what plays this file: %s." %
                        self.__missing)
        else:
            self.__fail("This file can't be played.")

    def __fail(self, why):
        if self.__failure is None:
            self.__failure = why
            self.__wanted = False
            self.__bin.set_state(Gst.State.NULL)
            self.emit("changed")

    def __on_end(self, bus, message):
        length = self.duration
        self.__has_ended = True
        self.__length = length or int(self.__place)
        self.__wanted = False
        self.__bin.set_state(Gst.State.PAUSED)
        self.emit("changed")


class Shape:
    """
        Reads a sound from its beginning to its end, as fast as it can be
        read, and says how loud it is along the way. The sound that plays
        doesn't wait for it
    """

    def __init__(self, uri, duration, heard, ended):
        """
            Begin to read
            @param uri as str
            @param duration as int (ms)
            @param heard as callable => (int, float): a bar, and its height
            @param ended as callable => (): all of it is read
        """
        self.__heard = heard
        self.__ended = ended
        self.__duration = max(1, duration) * 1000000
        self.__levels = []
        self.__at = 0
        # Three measurements to a bar, and none of them shorter than a
        # moment: a sound of a second has bars too
        every = max(Gst.MSECOND * 5, self.__duration // (BARS * 3))
        sink = Gst.parse_bin_from_description(
            "audioconvert ! audio/x-raw,channels=1 ! level name=level "
            "post-messages=true interval=%d ! fakesink sync=false" % every,
            True)
        self.__bin = player(uri, sink)
        self.__bus = self.__bin.get_bus()
        self.__bus.add_signal_watch()
        self.__told = [self.__bus.connect("message::" + name, method)
                       for (name, method) in (
                           ("element", self.__on_element),
                           ("eos", self.__on_end),
                           ("error", self.__on_end))]
        self.__bin.set_state(Gst.State.PLAYING)

    def close(self):
        """
            Stop reading
        """
        if self.__bin is None:
            return
        for number in self.__told:
            self.__bus.disconnect(number)
        self.__bus.remove_signal_watch()
        self.__bin.set_state(Gst.State.NULL)
        self.__bin = self.__bus = None

    def __on_element(self, bus, message):
        said = message.get_structure()
        if said is None or said.get_name() != "level":
            return
        (known, time) = said.get_clock_time("stream-time")
        try:
            loud = said.get_value("rms")[0]
        except (TypeError, IndexError):
            # Older bindings can't read a list of numbers: it is written
            # out instead
            text = said.to_string().partition("rms=")[2]
            try:
                loud = float(text.strip("(double)<{ ").split(",")[0]
                             .split(">")[0].split("}")[0])
            except ValueError:
                return
        bar = min(BARS - 1, time * BARS // self.__duration) if known\
            else self.__at
        while self.__at < bar:
            self.__tell()
        self.__levels.append(10 ** (max(-120, loud) / 20))

    def __tell(self):
        """
            One bar is read to its end
        """
        if self.__at < BARS:
            self.__heard(self.__at, heights(self.__levels))
        self.__levels = []
        self.__at += 1

    def __on_end(self, bus, message):
        # What is left is silence, also after a file that breaks off
        while self.__at < BARS:
            self.__tell()
        self.close()
        self.__ended()


class Card(Handy.ApplicationWindow):
    """
        The small window: the picture, the name, one line and one button.
        Everything in it is drawn by hand, as the page "only the artwork"
        is (wall_stage), whose light and shadow it has
    """

    def __init__(self, single):
        """
            Init window
            @param single as Single
        """
        Handy.ApplicationWindow.__init__(
            self, application=App(), title=NAME, icon_name=IDENTITY)
        self.__single = single
        self.__dress()
        self.set_resizable(False)
        self.__area = Gtk.DrawingArea()
        self.__area.set_size_request(WIDE, self.__high(None))
        self.__area.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK |
            Gdk.EventMask.LEAVE_NOTIFY_MASK |
            Gdk.EventMask.ENTER_NOTIFY_MASK |
            Gdk.EventMask.BUTTON_PRESS_MASK |
            Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.__area.connect("draw", self.__on_draw)
        self.__area.connect("motion-notify-event", self.__on_motion)
        self.__area.connect("leave-notify-event", self.__on_leave)
        self.__area.connect("button-press-event", self.__on_press)
        self.__area.connect("button-release-event", self.__on_release)
        # A screen reader reads what has the keyboard: the name, and
        # under it whether it plays, or why it can't
        self.__area.set_can_focus(True)
        self.__said = None
        self.__area.show()
        self.add(self.__area)
        self.connect("key-press-event", self.__on_key)
        self.connect("delete-event", lambda *x: single.close() or True)
        self.connect("notify::scale-factor", lambda *x: single.read_again())
        self.__told = accent.connect("changed", self.__on_accent)
        self.__on_accent()
        # What is shown, and what was shown before while one fades into
        # the other
        self.__one = self.__before = None
        self.__turned = 0
        self.__came = 0
        # Where the mouse is and when it last moved, what is held down,
        # where, and where somebody pulls the mark to (0 to 1)
        self.__pointer = None
        self.__awake = 0
        self.__held = None
        self.__pressed = (0, 0)
        self.__pulled = None
        # The button and the cross, coming and going: (from, to, since)
        self.__button = (0, 0, 0)
        self.__cross = (0, 0, 0)
        self.__tick_id = None
        self.__clock_id = None
        self.__every = 0
        self.__spots = {}

    def show_one(self, one):
        """
            Show a file, in the place of the one before it
            @param one as One
        """
        if self.__one is not None and self.__one is not one:
            (self.__before, self.__turned) = (self.__one, now())
        self.__one = one
        self.__pulled = None
        self.__area.set_size_request(WIDE, self.__high(one))
        self.set_title(one.name or NAME)
        self.__area.get_accessible().set_name(", ".join(
            text for text in (one.name, one.who) if text))
        if not self.get_visible():
            self.__came = now()
            self.__awake = now()
            if self.__moves():
                self.set_opacity(0)
                # Whatever becomes of the pictures in between: it is there
                GLib.timeout_add(COME_MS + 150, self.__be_there)
            self.present()
        self.renew()

    def renew(self):
        """
            Something changed: the button, the line, the shape
        """
        sound = self.__single.sound
        # While it plays the button goes when nothing moves; while it
        # stands still it stays. The cross is there under the mouse
        shown = sound is not None and sound.failure is None and (
            not sound.is_playing or now() - self.__awake < REST)
        self.__say()
        self.__go(("_Card__button", 1 if shown else 0),
                  ("_Card__cross", 1 if self.__pointer is not None else 0))
        if self.__clock_id is None and sound is not None and\
                sound.is_playing:
            self.__every = self.__rhythm()
            self.__clock_id = GLib.timeout_add(self.__every, self.__on_clock)
        self.__start_ticking()

    def wake(self):
        """
            The mouse moved, or a key was pressed: the button is back
        """
        self.__awake = now()
        self.renew()

    def leave(self):
        """
            Go away, and let go of everything
        """
        for number in (self.__clock_id,):
            if number is not None:
                GLib.source_remove(number)
        self.__clock_id = None
        accent.disconnect(self.__told)
        for provider in self.__sheets:
            Gtk.StyleContext.remove_provider_for_screen(
                Gdk.Screen.get_default(), provider)
        self.__one = self.__before = None
        self.destroy()

    def place_of(self, what):
        """
            Where something is, for tests
            @param what as str => "picture", "button", "cross", "line"
            @return (float, float, float, float)/None => x, y, width, height
        """
        return self.__spots.get(what)

    @property
    def one(self):
        """
            What is shown
            @return One/None
        """
        return self.__one

    @property
    def high(self):
        """
            How high it is
            @return int (px)
        """
        return self.__area.get_size_request()[1]

    @property
    def seen(self):
        """
            How much of the button and of the cross can be seen, for tests
            @return (float, float) => each from 0 to 1
        """
        return (self.__value(self.__button, FADE_MS),
                self.__value(self.__cross, FADE_MS))

#######################
# PRIVATE             #
#######################
    def __dress(self):
        """
            The large window's frame, edge and shadow. If that one was
            never made, its rules and its colours are read here, and taken
            away again with this window: the large one brings its own
        """
        self.__sheets = []
        self.get_style_context().add_class("wall")
        if App().main_window is not None:
            self.__colours = None
            return
        from lollypop.wall_kde import Shadow
        rules = Gtk.CssProvider()
        rules.load_from_data(CSS.encode("utf-8"))
        self.__colours = Gtk.CssProvider()
        for (provider, above) in ((rules, 10), (self.__colours, 11)):
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), provider,
                Gtk.STYLE_PROVIDER_PRIORITY_USER + above)
            self.__sheets.append(provider)
        accent.choose(App().settings.get_value("wall-missing").get_string()
                      == "desktop")
        accent.start(self, App().get_dbus_connection())
        self.__shadow = Shadow(self)

    def __say(self):
        """
            What the picture shows, in words, for whoever can't see it
        """
        sound = self.__single.sound
        if sound is None:
            return
        (count, many) = self.__single.count
        said = sound.failure or "%s%s" % (
            "Playing" if sound.is_playing else "Ended" if sound.has_ended
            else "Paused", ", %d of %d" % (count, many) if many > 1 else "")
        if said != self.__said:
            self.__said = said
            self.__area.get_accessible().set_description(said)

    def __be_there(self):
        if self.__one is not None:
            self.set_opacity(1)
        return False

    def __on_accent(self, *ignore):
        if self.__colours is not None:
            self.__colours.load_from_data(colours().encode("utf-8"))
        self.__area.queue_draw()

    def __moves(self):
        """
            True unless somebody switched the desktop's animations off
            @return bool
        """
        return Gtk.Settings.get_default().get_property(
            "gtk-enable-animations")

    def __high(self, one):
        """
            How high the window is: a long name has two lines
            @param one as One/None
            @return int
        """
        lines = 1 if one is None else laid(
            self.__area, one.name, SIDE, 17, True, 2).get_line_count()
        return EDGE + SIDE + 16 + 24 * lines + 22 + 44 + 30 + (
            4 if lines > 1 else 0)

    def __value(self, movement, long):
        """
            Where something is on its way
            @param movement as (float, float, float) => from, to, since
            @param long as float (ms)
            @return float
        """
        (start, end, since) = movement
        if not self.__moves():
            return end
        return start + (end - start) * ease((now() - since) / long)

    def __go(self, *wanted):
        """
            Send the button or the cross on its way, from where it is
            @param wanted as (str, float) => which, and where to
        """
        for (name, to) in wanted:
            movement = getattr(self, name)
            if movement[1] != to:
                setattr(self, name, (self.__value(movement, FADE_MS), to,
                                     now()))

    def __start_ticking(self):
        if self.__tick_id is None:
            self.__tick_id = self.__area.add_tick_callback(self.__on_tick)
        self.__area.queue_draw()

    def __on_tick(self, *ignore):
        """
            One picture of whatever moves
            @return bool
        """
        time = now()
        self.__area.queue_draw()
        comes = time - self.__came < COME_MS + 40
        if self.__moves():
            self.set_opacity(ease((time - self.__came) / COME_MS))
        elif self.get_opacity() < 1:
            self.set_opacity(1)
        if self.__before is not None and time - self.__turned > TURN_MS:
            self.__before = None
        one = self.__one
        grows = one is not None and (time - one.read_at < TURN_MS + 40 or any(
            time - since < GROW_MS + 40 for since in one.since))
        fades = any(time - movement[2] < FADE_MS + 40
                    for movement in (self.__button, self.__cross))
        if comes or grows or fades or self.__before is not None:
            return True
        self.__tick_id = None
        return False

    def __on_clock(self):
        """
            The mark goes on, and the button goes when nothing moved
            @return bool
        """
        sound = self.__single.sound
        if sound is None or not sound.is_playing or\
                self.__rhythm() != self.__every:
            # It stands still; or how long it is is known only now
            self.__clock_id = None
            self.renew()
            return False
        if self.__button[1] and now() - self.__awake >= REST:
            self.renew()
        self.__area.queue_draw()
        return True

    def __rhythm(self):
        """
            How often the mark is drawn anew: often enough to move without
            steps, never more often than the screen shows, and the time
            beside it is right to the second
            @return int (ms)
        """
        sound = self.__single.sound
        long = sound.duration if sound is not None else 0
        return max(16, min(250, int(long / (2 * SIDE)))) if long else 100

#######################
# PRIVATE: DRAWING    #
#######################
    def __on_draw(self, widget, cr):
        """
            Draw the card
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        (w, h) = (widget.get_allocated_width(),
                  widget.get_allocated_height())
        time = now()
        one = self.__one
        cr.set_source_rgb(*rgb("#0b0c0e"))
        cr.paint()
        if one is None:
            return
        turn = ease((time - self.__turned) / TURN_MS) if self.__moves()\
            and self.__before is not None else 1
        if turn < 1:
            self.__draw_ground(cr, self.__before, w, h, 1)
        self.__draw_ground(cr, one, w, h, turn)
        # The card comes up a little while it fades in; its ground stands
        came = self.__value((0, 1, self.__came), COME_MS)
        cr.translate(0, (1 - came) * RISE)
        (x, y, side) = (EDGE, EDGE, w - 2 * EDGE)
        self.__lay(one, x, y, side, h)
        if turn < 1:
            self.__draw_picture(cr, self.__before, x, y, side, 1, time)
        self.__draw_picture(cr, one, x, y, side, turn, time)
        self.__draw_words(cr, one, x, y + side + 16, side)
        self.__draw_line(cr, x, h - 30 - 22, side)
        self.__draw_buttons(cr, x, y, side)

    def __lay(self, one, x, y, side, h):
        """
            Where everything is that a hand can reach: the picture, the
            shape in it if there is one, the button in its middle, the
            cross in its corner, and the line, which takes hold of more
            than it shows
            @param one as One
            @param x as float
            @param y as float
            @param side as float
            @param h as float
        """
        sound = self.__single.sound
        aside = side * 0.09
        self.__spots = {
            "picture": (x, y, side, side),
            "button": (x + side / 2 - ROUND, y + side / 2 - ROUND,
                       2 * ROUND, 2 * ROUND),
            "cross": (x + side - 52, y, 52, 52)}
        if sound is not None and sound.failure is None:
            self.__spots["line"] = (x, h - 52 - HOLD, side, 2 * HOLD)
            if one.is_read and one.cover is None:
                self.__spots["shape"] = (x + aside, y, side - 2 * aside,
                                         side)

    def __draw_ground(self, cr, one, w, h, alpha):
        """
            Behind it all the cover's own light; for a sound without one
            the shade of its ground
            @param cr as cairo.Context
            @param one as One
            @param w as float
            @param h as float
            @param alpha as float
        """
        if one.ground is not None:
            cr.save()
            cr.scale(w / one.ground.get_width(), h / one.ground.get_height())
            cr.set_source_surface(one.ground, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_BILINEAR)
            cr.paint_with_alpha(alpha)
            cr.restore()
        else:
            cr.set_source_rgba(*(
                rgb("#15171a") if one.cover is not None or not one.is_read
                else accent.shade(one.record, 0.2, 0.45, "#15171a", ())),
                alpha)
            cr.paint()
        # Darker towards the edges, so that the picture is the brightest
        shade = cairo.RadialGradient(w / 2, EDGE + SIDE / 2, SIDE * 0.3,
                                     w / 2, h * 0.5, h * 0.74)
        shade.add_color_stop_rgba(0, 0, 0, 0, 0.3 * alpha)
        shade.add_color_stop_rgba(1, 0, 0, 0, 0.74 * alpha)
        cr.set_source(shade)
        cr.paint()

    def __draw_picture(self, cr, one, x, y, side, alpha, time):
        """
            The cover, the shape of the sound, or why there is neither
            @param cr as cairo.Context
            @param one as One
            @param x as float
            @param y as float
            @param side as float
            @param alpha as float
            @param time as float
        """
        from lollypop.wall_stage import soft_square
        if not one.is_read:
            return
        if self.__moves():
            # Late, after the window: then it doesn't jump in
            alpha = min(alpha, ease((time - one.read_at) / TURN_MS))
        # The light comes from above: the shadow falls below the picture
        cr.save()
        cr.translate(x - side / 4, y - side / 4 + side * 0.028)
        cr.scale(side / 200, side / 200)
        cr.set_source_rgba(0, 0, 0, 0.7 * alpha)
        cr.mask_surface(soft_square(), 0, 0)
        cr.restore()
        sound = self.__single.sound
        failure = sound.failure if sound is not None and\
            one is self.__one else None
        if one.cover is not None and failure is None:
            cr.save()
            cr.rectangle(x, y, side, side)
            cr.clip()
            cr.translate(x, y)
            cr.scale(side / one.cover.get_width(),
                     side / one.cover.get_height())
            cr.set_source_surface(one.cover, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_GOOD)
            cr.paint_with_alpha(alpha)
            cr.restore()
            return
        ground = accent.tile(one.record, "#1d2025")
        cr.rectangle(x, y, side, side)
        cr.set_source_rgba(*ground, alpha)
        cr.fill()
        if failure is not None:
            # Where an opened record has its name: at the lower left
            layout = laid(self.__area, failure, side - 44, 16, False, 4)
            cr.set_source_rgba(*rgb("#eef0f3"), alpha)
            cr.move_to(x + 22, y + side - 20 - layout.get_pixel_size()[1])
            PangoCairo.show_layout(cr, layout)
            return
        self.__draw_shape(cr, one, x, y, side, alpha, time, ground)

    def __draw_shape(self, cr, one, x, y, side, alpha, time, ground):
        """
            The shape of a sound: upright bars, mirrored at the middle, as
            high as it is loud there. What has played is white
            @param cr as cairo.Context
            @param one as One
            @param x as float
            @param y as float
            @param side as float
            @param alpha as float
            @param time as float
            @param ground as (float, float, float) => what they stand on
        """
        aside = side * 0.09
        pitch = (side - 2 * aside) / BARS
        (middle, most) = (y + side / 2, side * 0.33)
        played = self.__played() if one is self.__one else 0
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(BAR)
        for (i, high) in enumerate(one.bars):
            if high is None:
                continue
            grown = ease((time - one.since[i]) / GROW_MS) if self.__moves()\
                else 1
            half = high * most * grown
            at = x + aside + (i + 0.5) * pitch
            cr.move_to(at, middle - half - 0.01)
            cr.line_to(at, middle + half)
        path = cr.copy_path()
        # The rest is a lighter shade of the ground it stands on
        cr.set_source_rgba(*[v + (1 - v) * 0.3 for v in ground], alpha)
        cr.stroke()
        cr.save()
        cr.rectangle(x, y, aside + (side - 2 * aside) * played, side)
        cr.clip()
        cr.append_path(path)
        cr.set_source_rgba(1, 1, 1, alpha)
        cr.stroke()
        cr.restore()
        spot = self.__pointer
        if self.__find(*spot) == "shape" if spot else False:
            # Where a press would go
            cr.rectangle(round(spot[0]), middle - most, 1, 2 * most)
            cr.set_source_rgba(1, 1, 1, 0.45 * alpha)
            cr.fill()

    def __draw_words(self, cr, one, x, y, side):
        """
            The name, and under it who plays or when it was made
            @param cr as cairo.Context
            @param one as One
            @param x as float
            @param y as float
            @param side as float
        """
        (ignore, high) = write(self.__area, cr, one.name, x, y, side, 17,
                               "#ffffff", True, lines=2)
        y += max(26, high + 6)
        (count, many) = self.__single.count
        room = side
        if many > 1:
            (taken, ignore) = write(self.__area, cr, "%d of %d" % (
                count, many), x, y + 1, side, 12.5, TEXT2, right=True)
            room -= taken + 14
        write(self.__area, cr, one.who, x, y, room, 13.5, "#d0d4da")

    def __played(self):
        """
            How much of the sound has played, or would have where somebody
            pulls the mark to
            @return float => 0 to 1
        """
        if self.__pulled is not None:
            return self.__pulled
        sound = self.__single.sound
        if sound is None or sound.duration <= 0:
            return 0
        return min(1, max(0, sound.position / sound.duration))

    def __draw_line(self, cr, x, y, side):
        """
            One line with the white mark on it: how far it is at the left,
            how long it is at the right
            @param cr as cairo.Context
            @param x as float
            @param y as float => its middle
            @param side as float
        """
        sound = self.__single.sound
        if sound is None or sound.failure is not None:
            # Nothing to hear, nowhere to go in it
            return
        played = self.__played()
        length = sound.duration
        mark = x + side * played
        hot = self.__held == "line" or self.__pointer is not None and\
            self.__held is None and self.__find(*self.__pointer) == "line"
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(2)
        for (start, end, alpha) in ((x, x + side, 0.26), (x, mark, 1)):
            if end - start >= 1:
                cr.move_to(start, y)
                cr.line_to(end, y)
                cr.set_source_rgba(1, 1, 1, alpha)
                cr.stroke()
        tall = 9 if hot else 7
        cr.set_line_width(BAR)
        cr.move_to(mark, y - tall)
        cr.line_to(mark, y + tall)
        cr.set_source_rgb(1, 1, 1)
        cr.stroke()
        if length > 0:
            write(self.__area, cr, ms(length * played), x, y + 13, side / 2,
                  12, TEXT2)
            write(self.__area, cr, ms(length), x + side / 2, y + 13,
                  side / 2, 12, TEXT2, right=True)

    def __draw_buttons(self, cr, x, y, side):
        """
            Play or pause, round, in the middle of the picture where an
            opened record has it, and the closing cross in its corner
            @param cr as cairo.Context
            @param x as float
            @param y as float
            @param side as float
        """
        sound = self.__single.sound
        (cx, cy) = (x + side / 2, y + side / 2)
        alpha = self.__value(self.__button, FADE_MS)
        if alpha > 0.004 and sound is not None:
            r = ROUND * (0.96 if self.__held in ("button", "cover") else 1)
            disc(cr, cx, cy, r, 0.95 * alpha)
            cr.set_source_rgba(1, 1, 1, alpha)
            if sound.is_playing:
                for d in (-9, 3):
                    cr.rectangle(cx + d, cy - 12, 6, 24)
                    cr.fill()
            else:
                cr.move_to(cx - 8, cy - 13.5)
                cr.line_to(cx + 15, cy)
                cr.line_to(cx - 8, cy + 13.5)
                cr.close_path()
                cr.fill()
        (cx, cy) = (x + side - 26, y + 26)
        alpha = self.__value(self.__cross, FADE_MS)
        if alpha > 0.004:
            on = self.__pointer is not None and\
                self.__find(*self.__pointer) == "cross"
            disc(cr, cx, cy, CROSS, alpha)
            cr.set_source_rgba(1, 1, 1, alpha * (1 if on else 0.8))
            cr.set_line_width(1.7)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            for d in (1, -1):
                cr.move_to(cx - 4.5, cy - 4.5 * d)
                cr.line_to(cx + 4.5, cy + 4.5 * d)
                cr.stroke()

#######################
# PRIVATE: THE HAND   #
#######################
    def __find(self, x, y):
        """
            What is under a point
            @param x as float
            @param y as float
            @return str/None
        """
        one = self.__one
        sound = self.__single.sound
        for name in ("cross", "button", "shape", "picture", "line"):
            if name not in self.__spots:
                continue
            (sx, sy, wide, high) = self.__spots[name]
            if not (sx <= x < sx + wide and sy <= y < sy + high):
                continue
            if name == "cross":
                return name
            if sound is None or sound.failure is not None or one is None:
                return None
            if name == "button":
                # Round, as it looks; on a cover it is one with the cover
                (dx, dy) = (x - sx - wide / 2, y - sy - high / 2)
                if dx * dx + dy * dy > (wide / 2) ** 2 or\
                        one.cover is not None:
                    continue
                return name
            if name == "picture":
                # A cover is all button; around a shape there is nothing
                return "cover" if one.cover is not None else None
            return name
        return None

    def __at(self, name, x):
        """
            Which part of the sound a place on the line or in the shape is
            @param name as str => "line" or "shape"
            @param x as float
            @return float => 0 to 1
        """
        (sx, sy, wide, high) = self.__spots[name]
        return min(1, max(0, (x - sx) / wide))

    def __set_cursor(self, found):
        window = self.__area.get_window()
        if window is not None:
            window.set_cursor(Gdk.Cursor.new_from_name(
                self.get_display(), "pointer") if found else None)

    def __on_motion(self, widget, event):
        self.__pointer = (event.x, event.y)
        if self.__held in ("line", "shape"):
            self.__pulled = self.__at(self.__held, event.x)
        elif self.__held in ("cover", "ground") and max(
                abs(event.x_root - self.__pressed[0]),
                abs(event.y_root - self.__pressed[1])) > 5:
            # Pulled: the window goes along, anywhere
            self.__held = None
            self.begin_move_drag(1, int(event.x_root), int(event.y_root),
                                 event.time)
        self.__set_cursor(self.__find(event.x, event.y))
        self.wake()
        return True

    def __on_leave(self, widget, event):
        if self.__held is None:
            self.__pointer = None
            self.renew()
        return False

    def __on_press(self, widget, event):
        if event.button != 1 or event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        self.__pointer = (event.x, event.y)
        self.__held = self.__find(event.x, event.y) or "ground"
        self.__pressed = (event.x_root, event.y_root)
        if self.__held in ("line", "shape"):
            self.__pulled = self.__at(self.__held, event.x)
        self.wake()
        return True

    def __on_release(self, widget, event):
        if event.button != 1:
            return True
        (held, self.__held) = (self.__held, None)
        found = self.__find(event.x, event.y)
        single = self.__single
        if held in ("line", "shape") and self.__pulled is not None:
            (pulled, self.__pulled) = (self.__pulled, None)
            if single.sound is not None:
                single.seek(pulled * single.sound.duration)
        elif held == "cross" and found == "cross":
            single.close()
            return True
        elif held in ("button", "cover") and found == held:
            single.play_pause()
        self.wake()
        return True

    def __on_key(self, window, event):
        """
            Space plays and pauses, left and right go ten seconds, Escape
            closes; among several files the arrows up and down and the Page
            keys go from one to the other
        """
        single = self.__single
        key = event.keyval
        with_control = event.state & Gdk.ModifierType.CONTROL_MASK
        if with_control and key in (Gdk.KEY_w, Gdk.KEY_W):
            single.close()
            return True
        if event.state & (Gdk.ModifierType.CONTROL_MASK |
                          Gdk.ModifierType.MOD1_MASK):
            # The large window's keys are not this one's. Leaving the
            # program and the loudness are everybody's
            return not (with_control and key in (Gdk.KEY_q, Gdk.KEY_Q) or
                        key in (Gdk.KEY_Up, Gdk.KEY_Down))
        if key == Gdk.KEY_Escape:
            single.close()
            return True
        elif key in (Gdk.KEY_space, Gdk.KEY_KP_Space, Gdk.KEY_Return,
                     Gdk.KEY_KP_Enter):
            single.play_pause()
        elif key in (Gdk.KEY_Left, Gdk.KEY_KP_Left):
            single.step(-STEP)
        elif key in (Gdk.KEY_Right, Gdk.KEY_KP_Right):
            single.step(STEP)
        elif key in (Gdk.KEY_Down, Gdk.KEY_Page_Down, Gdk.KEY_KP_Down):
            single.go(1)
        elif key in (Gdk.KEY_Up, Gdk.KEY_Page_Up, Gdk.KEY_KP_Up):
            single.go(-1)
        else:
            return False
        self.wake()
        return True


class Single(GObject.Object):
    """
        What is open by itself, if anything is. There is one of these, as
        there is one player
    """
    __gsignals__ = {
        # Another file, playing or standing still, opened or closed:
        # whatever the desktop's own buttons show is to be said again
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        """
            Init with nothing open
        """
        GObject.Object.__init__(self)
        self.__card = None
        self.__uris = []
        self.__at = 0
        self.__one = None
        self.__sound = None
        self.__shape = None
        self.__reader = Reader()
        self.__asked = 0
        self.__wait_id = None
        # The music played when this was opened: it goes on afterwards.
        # While it goes quiet: the source of the clock that turns it down
        self.__goes_on = False
        self.__quiet_id = None
        self.__heard = None

    def open(self, uris):
        """
            Play these files by themselves, one after the other. Whatever
            was open before gives way
            @param uris as [str]
        """
        if not uris:
            return
        if self.__heard is None:
            music = App().player
            self.__heard = [
                music.connect("status-changed", lambda x: GLib.idle_add(
                    self.__on_music)),
                music.connect("volume-changed", lambda x: self.__sound and
                              self.__sound.set_loudness(music.volume))]
        if self.__card is None:
            self.__card = Card(self)
        self.__uris = list(uris)
        self.__play(0)
        if self.__card.get_visible():
            # To the front: somebody just asked for it. A new one comes
            # when it knows what it shows
            self.__card.present()

    def close(self):
        """
            Close it. Everything is as it was before, and the music goes on
            if it played
        """
        if self.__card is None:
            return
        self.__forget()
        (card, self.__card) = (self.__card, None)
        self.__uris = []
        self.__one = None
        card.leave()
        self.emit("changed")
        self.__let_music_go_on()
        App().single_closed()

    def read_again(self):
        """
            The picture is wanted finer, or less fine: the window went to
            another screen
        """
        if self.__one is not None:
            self.__read(self.__one)

    def play(self):
        """
            Go on
        """
        if self.__sound is not None and not self.__sound.is_playing:
            self.__quieten_music()
            self.__sound.play()

    def pause(self):
        """
            Stand still
        """
        if self.__sound is not None:
            self.__sound.pause()

    def play_pause(self):
        """
            The one button
        """
        if self.__sound is not None and self.__sound.is_playing:
            self.pause()
        else:
            self.play()

    def seek(self, position):
        """
            Go to a place
            @param position as float (ms)
        """
        if self.__sound is not None:
            self.__sound.seek(position)

    def step(self, by):
        """
            Go on a bit, or back
            @param by as int (ms)
        """
        if self.__sound is not None and not self.__sound.has_ended:
            self.__sound.seek(self.__sound.position + by)
        elif self.__sound is not None and by < 0:
            self.__sound.seek(self.__sound.duration + by)

    def go(self, by):
        """
            To the next of several files, or the one before
            @param by as int => 1 or -1
            @return bool => True if there is one
        """
        if self.__card is None or\
                not 0 <= self.__at + by < len(self.__uris):
            return False
        self.__play(self.__at + by)
        return True

    @property
    def is_open(self):
        """
            True while a file is shown by itself
            @return bool
        """
        return self.__card is not None

    @property
    def card(self):
        """
            The window
            @return Card/None
        """
        return self.__card

    @property
    def sound(self):
        """
            What plays it
            @return Sound/None
        """
        return self.__sound

    @property
    def one(self):
        """
            The file that is open, and what is known of it
            @return One/None
        """
        return self.__one

    @property
    def count(self):
        """
            Which of how many it is
            @return (int, int)
        """
        return (self.__at + 1, len(self.__uris))

#######################
# PRIVATE             #
#######################
    def __play(self, at):
        """
            Play one of the files, and find out what it is
            @param at as int
        """
        self.__forget()
        self.__at = at
        one = self.__one = One(self.__uris[at])
        self.__quieten_music()
        self.__sound = Sound(one.uri, App().player.volume)
        self.__sound.connect("changed", self.__on_sound)
        self.__read(one)
        # The window doesn't wait long for what the file says of itself
        self.__wait_id = GLib.timeout_add(WAIT_MS, self.__show, one)
        self.emit("changed")

    def __forget(self):
        """
            Let go of the file that is open
        """
        if self.__wait_id is not None:
            GLib.source_remove(self.__wait_id)
            self.__wait_id = None
        for part in (self.__shape, self.__sound):
            if part is not None:
                part.close()
        self.__shape = self.__sound = None
        self.__asked += 1

    def __read(self, one):
        self.__asked += 1
        card = self.__card
        scale = card.get_scale_factor()
        self.__reader.ask(
            lambda found, asked=self.__asked: self.__on_read(
                asked, one, found, scale),
            one.uri, SIDE, card.high, scale)

    def __on_read(self, asked, one, found, scale):
        """
            What the file says of itself is known
            @param asked as int => only the newest counts
            @param one as One
            @param found as {} => see read()
            @param scale as int
        """
        if asked != self.__asked or one is not self.__one:
            return False
        for name in ("name", "who", "record"):
            setattr(one, name, found.get(name) or getattr(one, name))
        one.duration = found.get("duration", 0)
        window = self.__card.get_window()
        for name in ("cover", "ground"):
            pixbuf = found.get(name)
            setattr(one, name, None if pixbuf is None else
                    Gdk.cairo_surface_create_from_pixbuf(pixbuf, 1, window))
        again = one.is_read
        if not again:
            (one.is_read, one.read_at) = (True, now())
        if self.__sound is not None:
            self.__sound.expect(one.duration)
        if one.cover is None and not again:
            GLib.idle_add(self.__shape_of, one)
        self.__show(one)
        self.emit("changed")
        return False

    def __shape_of(self, one):
        """
            Read the shape of a sound that has no picture
            @param one as One
        """
        if one is not self.__one or self.__shape is not None or\
                self.__sound is None or self.__sound.failure is not None:
            return False
        length = one.duration or self.__sound.duration
        if length <= 0:
            return False

        def heard(bar, high):
            if one is self.__one:
                (one.bars[bar], one.since[bar]) = (high, now())
                self.__card.renew()

        def ended():
            self.__shape = None
        self.__shape = Shape(one.uri, length, heard, ended)
        return False

    def __show(self, one):
        """
            Bring a file into the window: once it is read, or after a
            moment as much as is known of it
            @param one as One
        """
        if self.__wait_id is not None:
            GLib.source_remove(self.__wait_id)
            self.__wait_id = None
        if one is self.__one and self.__card is not None:
            self.__card.show_one(one)
        return False

    def __on_sound(self, sound):
        if sound is not self.__sound:
            return
        if sound.has_ended and self.go(1):
            # Several files play one after the other
            return
        if self.__card is not None:
            self.__card.wake() if sound.failure is None\
                else self.__card.renew()
        self.emit("changed")

#######################
# PRIVATE: THE MUSIC  #
#######################
    def __quieten_music(self):
        """
            The music pauses softly. Where it was, and that it played, is
            all that is kept of it
        """
        music = App().player
        if not music.is_playing or self.__quiet_id is not None:
            return
        self.__goes_on = True
        began = now()

        def on_time():
            part = (now() - began) / SOFT_MS
            if part < 1:
                # Evenly: to the ear that is soft, where a picture wants
                # a quick start
                music.soften(1 - part)
                return True
            self.__quiet_id = None
            music.soften(0)
            if music.is_playing:
                music.pause()
            else:
                # Its last song ended meanwhile: nothing is there to go on
                self.__goes_on = False
            music.soften(1)
            return False
        self.__quiet_id = GLib.timeout_add(16, on_time)

    def __let_music_go_on(self):
        """
            The music goes on at its place, softly, if it played before
        """
        music = App().player
        if self.__quiet_id is not None:
            # It hadn't gone quiet yet
            GLib.source_remove(self.__quiet_id)
            self.__quiet_id = None
            music.soften(1)
        (went, self.__goes_on) = (self.__goes_on, False)
        if not went or music.is_playing or music.current_track.id is None:
            return
        began = now()
        music.soften(0)
        music.play()

        def on_time():
            part = min(1, (now() - began) / SOFT_MS)
            music.soften(part)
            return part < 1
        GLib.timeout_add(16, on_time)

    def __on_music(self):
        """
            The music began by itself: somebody chose a song in the large
            window. Then that is what they want to hear
        """
        if self.__quiet_id is None and self.__sound is not None and\
                self.__sound.is_playing and App().player.is_playing:
            self.__goes_on = False
            self.__sound.pause()
        return False

    def hold_music(self):
        """
            The large window came while this plays, and with it the music
            where it left off: it waits until this is closed
        """
        if self.__sound is not None and self.__sound.is_playing and\
                App().player.is_playing:
            App().player.pause()
            self.__goes_on = True


# The one there is
single = Single()
