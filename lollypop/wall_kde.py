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

from gi.repository import Gdk, Gio, GLib, Gtk

import os
import re
import stat
from threading import Thread

from lollypop.logger import Logger
from lollypop.wall_theme import SIDES

"""
    On KDE the windows cast the shadow somebody chose there: its colour, its
    size, its strength. A window that draws its own frame, as ours, is not
    told (KDE's bug 451156, open since 2022), but all three stand in plain
    files: so Canzone reads them and casts the same shadow as the windows
    around it. Breeze's, and Klassy's, which is Breeze's with more choices.
    On every other desktop the files don't count, and a black shadow, which
    is what nobody chose, leaves the edge as wall_theme draws it.
    The reading and the sums know no window: they can be tried by themselves
    (dev/tests/test_kde.py; what is drawn, against Breeze's own sum:
    dev/tests/inside_klassy.py).
"""

# Two shadows, one on the other, for each of the five sizes: how far down,
# how wide the blur, how strong (breezedecoration.cpp, the same in Klassy)
SHADOWS = ((),
           ((4, 16, 1.0), (2, 8, 0.4)),
           ((8, 32, 0.9), (4, 16, 0.3)),
           ((12, 48, 0.8), (6, 24, 0.2)),
           ((16, 64, 0.7), (8, 32, 0.1)))
SIZES = ("none", "small", "medium", "large", "verylarge")
(NONE, LARGE) = (0, 3)
BLACK = (0, 0, 0, 255)
# What such a file is at most: nobody's is a hundredth of it
LARGEST = 1 << 20
# Which files say it, and the folder of the newer Klassy's
FILES = ("kwinrc", "breezerc", "klassyrc", "klassy/klassyrc")
NAMES = {"kwinrc", "breezerc", "klassyrc", "klassy"}
# The window as one among others: filling the screen, or against an edge of
# it, it keeps the edge wall_theme gives it
LOOSE = "window.wall.csd%s:not(.maximized):not(.fullscreen)" % "".join(
    ":not(.tiled%s)" % side for side in SIDES)
# wall_theme's own two lines around the window
LINE = "0 0 0 1px alpha(mix(%s, #eef0f3, 0.25), 0.55)"
GREY = "0 0 0 1px rgba(169, 174, 183, 0.32)"


def is_kde(env):
    """
        True on KDE's desktop
        @param env as {str: str}
        @return bool
    """
    return "KDE" in env.get("XDG_CURRENT_DESKTOP", "") or\
        env.get("KDE_FULL_SESSION") == "true"


def folders(env):
    """
        Where settings lie: one's own first, then the system's
        @param env as {str: str}
        @return [str]
    """
    home = env.get("XDG_CONFIG_HOME") or os.path.join(
        env.get("HOME") or os.path.expanduser("~"), ".config")
    more = (env.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":")
    return [home] + [folder for folder in more if folder.startswith("/")]


def elsewhere(env):
    """
        Those of one's own files that are links to a file in another
        folder, as somebody has them who keeps his settings in a folder of
        their own: where they really lie
        @param env as {str: str}
        @return {str}
    """
    found = set()
    for name in FILES:
        path = os.path.join(folders(env)[0], name)
        real = os.path.realpath(path)
        if os.path.dirname(real) != os.path.realpath(os.path.dirname(path)):
            found.add(real)
    return found


def groups(path):
    """
        What one of KDE's files says. They are not Python's ini: groups
        lie in groups ("[a][b]"), a key may end in "[$e]" or in a language,
        and a line without "=" is a key that says nothing. A broken file
        says what can be read of it, an unreadable one nothing
        @param path as str
        @return {str: {str: str/None}}/None => by group, "a][b" for one in
                another; a value of None: the key was taken back ("[$d]").
                None: there is no such file
    """
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            return {}
        with open(path, "rb") as f:
            text = f.read(LARGEST).decode("utf-8", "replace")
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError):
        return {}
    found = {}
    group = ""
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("["):
            # "[$i]" after it: nobody may change this group. It is the same
            group = re.sub(r"\[\$i\]$", "", line)[1:]
            group = group[:-1] if group.endswith("]") else group
            continue
        (key, mark, value) = line.partition("=")
        if not key or key.startswith("#"):
            continue
        (key, *marks) = key.strip().split("[")
        if any(not m.startswith("$") for m in marks):
            # In one language only
            continue
        gone = [m for m in marks if "d" in m]
        found.setdefault(group, {})[key] = None if gone else value.strip()
    return found


def said(files, group, *keys):
    """
        What the files say for a key: the first one that has it counts,
        and the first of its names before the others
        @param files as [{}/None] => see groups(), the one that counts first
        @param group as str
        @param keys as (str)
        @return str/None
    """
    for key in keys:
        for file in files:
            if file and key in file.get(group, {}):
                return file[group][key]
    return None


def colour(text):
    """
        A colour as KDE writes it: "61,174,233", a fourth number is its
        alpha, or "#3daee9"
        @param text as str/None
        @return (int, int, int, int)/None => None: that is no colour
    """
    text = (text or "").strip()
    if re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", text):
        digits = text[1:]
        if len(digits) == 3:
            digits = "".join(d * 2 for d in digits)
        # Qt's eight digits begin with the alpha
        numbers = [int(digits[-6:][n:n + 2], 16) for n in (0, 2, 4)] +\
            [int(digits[:-6] or "ff", 16)]
        return tuple(numbers)
    if not re.fullmatch(r"\s*[0-9]{1,3}\s*(,\s*[0-9]{1,3}\s*){2,3}", text):
        return None
    numbers = [int(n) for n in text.split(",")]
    if max(numbers) > 255:
        return None
    return tuple(numbers + [255])[:4]


def size(text):
    """
        A size as KDE writes it: "ShadowLarge", "Large" in Klassy since 6.7,
        in theory a number
        @param text as str/None
        @return int/None => in SHADOWS
    """
    name = (text or "").strip().lower()
    if name.startswith("shadow"):
        name = name[6:]
    if name in SIZES:
        return SIZES.index(name)
    return int(name) if re.fullmatch("[0-4]", name) else None


def strength(text):
    """
        A strength as KDE keeps it: from 25 to 255
        @param text as str/None
        @return int/None
    """
    if not re.fullmatch(r"\s*-?[0-9]{1,6}\s*", text or ""):
        return None
    return min(255, max(25, int(text)))


def shadow(env=os.environ):
    """
        The shadow KDE's windows cast, as its files say it
        @param env as {str: str}
        @return (front, behind)/None => each (colour, size, strength), for
                the window in front and for one behind another. None: this
                is no KDE, or its windows wear a style whose shadow we don't
                know
    """
    if not is_kde(env):
        return None

    def files(name):
        return [groups(os.path.join(folder, name)) for folder in folders(env)]

    style = said(files("kwinrc"), "org.kde.kdecoration2", "library")
    style = (style or "org.kde.breeze").strip().lower()
    if style == "org.kde.breeze":
        (found, group) = (files("breezerc"), "Common")
    elif style == "org.kde.klassy":
        # Since 5.27.1 it has a folder of its own, and a group for shadows.
        # Once the folder is there, the older file is nobody's any more
        (found, group) = (files("klassy/klassyrc"), "ShadowStyle")
        if not [folder for folder in folders(env)
                if os.path.isdir(os.path.join(folder, "klassy"))]:
            (found, group) = (files("klassyrc"), "Common")
    else:
        return None

    def one(state, usual):
        read = (colour(said(found, group, "ShadowColor" + state)),
                size(said(found, group, "ShadowSize" + state)),
                strength(said(found, group, "ShadowStrength" + state)))
        return tuple(b if a is None else a for (a, b) in zip(read, usual))

    # Klassy since 6.7 has three for the window in front and three for one
    # behind, and reads no others. What an older one wrote stays in the
    # file: so the older names count only until the newer Klassy has left
    # its mark there, or one of its names
    if group == "ShadowStyle" and (
            (said(found, "Global", "MigratedPre674") or "").lower() == "true"
            or [key for file in found for key in (file or {}).get(group, {})
                if key.startswith("Shadow") and key.endswith("ctive")]):
        return (one("Active", (BLACK, LARGE, 255)),
                one("Inactive", (BLACK, LARGE, 128)))
    # Before, and in Breeze: behind it is the same at half the strength
    front = one("", (BLACK, LARGE, 255))
    return (front, (front[0], front[1], front[2] / 2))


def is_chosen(found):
    """
        True if somebody chose a shadow there: a colour, or none at all.
        Black is what KDE begins with, and on a dark desktop no shadow
        @param found as (front, behind)/None => see shadow()
        @return bool
    """
    return found is not None and (
        found[0][0][:3] != BLACK[:3] or found[0][1] == NONE)


def layers(colour, size, strength, seen=True):
    """
        A shadow in GTK's words. KDE's number for a blur is that of CSS,
        twice the blur's standard deviation; GTK 3 takes its number for the
        deviation itself, and each of its three boxes is a dot narrower
        than Breeze's. With half the number and one more the two lie within
        2.5 hundredths of the full colour at every distance (measured on
        1 Jan 2027 with Gtk.render_background, on single and on double
        fineness; with half alone the smallest is out by 4.4)
        @param colour as (int, int, int, int)
        @param size as int => in SHADOWS
        @param strength as number => of 255
        @param seen as bool => False: only its room
        @return [str]
    """
    if not seen:
        return ["0 %dpx %dpx transparent" % (down, blur // 2 + 1)
                for (down, blur, opacity) in SHADOWS[size]]
    return ["0 %dpx %dpx rgba(%d, %d, %d, %.4f)" % (
            (down, blur // 2 + 1) + tuple(colour[:3]) +
            (opacity * colour[3] / 255 * strength / 255,))
            for (down, blur, opacity) in SHADOWS[size]]


def rules(found):
    """
        The window's edge with KDE's shadow, as rules that go above
        wall_theme's. The fine line stays: in front in the shadow's colour,
        behind in grey. Both states take the same room, or the window
        would jump
        @param found as (front, behind)/None => see shadow()
        @return str => empty: the edge stays as wall_theme draws it
    """
    if not is_chosen(found):
        return ""
    (front, behind) = found
    line = LINE % ("rgb(%d, %d, %d)" % front[0][:3]
                   if front[0][:3] != BLACK[:3]
                   else "@wall_edge")
    ours = [line] + layers(*front)
    theirs = [GREY] + layers(*behind)
    if front[1] != behind[1]:
        ours += layers(*behind, seen=False)
        theirs += layers(*front, seen=False)
    return "%s decoration { box-shadow: %s; }\n"\
        "%s decoration:backdrop { box-shadow: %s; }\n" % (
            LOOSE, ", ".join(ours), LOOSE, ", ".join(theirs))


class Shadow:
    """
        Gives the window KDE's shadow, and another one when somebody
        chooses another there
    """

    def __init__(self, window):
        """
            Read what KDE says, and watch its files. On other desktops
            nothing is read and nothing watched
            @param window as Gtk.Window => before it is on the screen
        """
        self.__window = window
        self.__rules = ""
        self.__found = ""
        self.__provider = None
        self.__watched = {}
        self.__links = set()
        self.__soon = None
        self.__then = None
        if not is_kde(os.environ):
            return
        self.__provider = Gtk.CssProvider()
        # One step above wall_theme's
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.__provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 11)
        window.connect("map-event", self.__on_back)
        window.connect("window-state-event", self.__on_back)
        home = folders(os.environ)[0]
        self.__watch(home)
        self.__watch(os.path.join(home, "klassy"))
        # A home that answers slowly doesn't hold up the start: its shadow
        # comes when it has answered
        self.__read().join(0.2)
        self.__take()

    @property
    def rules(self):
        """
            The rules the window has now
            @return str
        """
        return self.__rules

#######################
# PRIVATE             #
#######################
    def __read(self):
        """
            Read the files, aside
            @return Thread
        """
        def read():
            links = set()
            try:
                self.__found = rules(shadow())
                links = elsewhere(os.environ)
            except Exception as e:
                Logger.error("Shadow::__read(): %s", e)
                self.__found = ""
            GLib.idle_add(self.__heard, links)

        thread = Thread(target=read, daemon=True)
        thread.start()
        return thread

    def __heard(self, links):
        """
            The files were read. Those that are links are watched where
            they really lie, from now on, and read once more: they may
            have changed meanwhile
            @param links as {str} => see elsewhere()
        """
        home = folders(os.environ)[0]
        theirs = {os.path.dirname(path) for path in links}
        for folder in set(self.__watched) - theirs -\
                {home, os.path.join(home, "klassy")}:
            self.__watched.pop(folder).cancel()
        self.__links = links
        if [folder for folder in theirs if self.__watch(folder)]:
            self.__read()
        self.__take()

    def __take(self):
        """
            Hand the window what was read, if it is something else. Not
            while it is closed, put away or fills the screen: GTK keeps
            the place and the size of a window among others to the dot
            when the room around it changes, but one that comes back would
            come back with the old room counted in
        """
        self.__then = None
        if self.__found == self.__rules:
            return
        window = self.__window.get_window()
        if window is not None and (
                not self.__window.get_mapped() or window.get_state() & (
                    Gdk.WindowState.MAXIMIZED | Gdk.WindowState.FULLSCREEN |
                    Gdk.WindowState.ICONIFIED | Gdk.WindowState.WITHDRAWN)):
            return
        self.__rules = self.__found
        self.__provider.load_from_data(self.__rules.encode("utf-8"))

    def __on_back(self, window, event):
        """
            The window is there again, or no longer fills the screen: once
            it stands, it gets the shadow that waited
        """
        if self.__found != self.__rules and self.__then is None:
            self.__then = GLib.timeout_add(300, self.__take)

    def __watch(self, folder):
        """
            Watch a folder for KDE writing one of its files: it makes a
            new one and gives it the old one's name. The system's own
            folders are not watched: what stands there doesn't change
            while somebody sits at the desktop
            @param folder as str
            @return bool => True: it is watched from now on
        """
        if folder in self.__watched or not os.path.isdir(folder):
            return False
        try:
            monitor = Gio.File.new_for_path(folder).monitor_directory(
                Gio.FileMonitorFlags.NONE, None)
        except GLib.Error:
            return False
        monitor.connect("changed", self.__on_changed)
        self.__watched[folder] = monitor
        return True

    def __on_changed(self, monitor, file, other, event):
        """
            Something in a watched folder is new: if it is one of ours,
            read again, once it has been quiet for a moment
        """
        paths = [f.get_path() for f in (file, other) if f is not None]
        if not [path for path in paths if path in self.__links or
                os.path.basename(path) in NAMES]:
            return
        if self.__soon is not None:
            GLib.source_remove(self.__soon)
        self.__soon = GLib.timeout_add(250, self.__look)

    def __look(self):
        """
            Read again, and watch Klassy's folder if it has one by now
        """
        self.__soon = None
        self.__watch(os.path.join(folders(os.environ)[0], "klassy"))
        self.__read()
