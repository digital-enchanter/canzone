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

import sqlite3
from os import listdir, makedirs, path, rename, walk
from shutil import Error, copy2, copytree, rmtree

from gi.repository import Gio, GLib

"""
    The first start: whoever used Lollypop before finds everything here again,
    the library, the lists, the stars, the pictures and the preferences. They
    are copied: Lollypop and all that is its own stay as they are.
    Runs before anything else of the program is loaded.
"""

OLD = "org.gnome.Lollypop"
NOT_ASKED = ("cs-api-key", "network-access-acl", "recent-youtube-dl",
             "invidious-server", "web-search", "listenbrainz-user-token",
             # It filled lists anew from files at every start, over whatever
             # somebody had put into them
             "import-playlists",
             # The engine's own: Canzone has no switch for them, and songs
             # would come in another order than the line shows
             "shuffle", "repeat", "party-ids", "transitions-party-only")
# Lollypop from Flathub keeps its things apart from everybody else's
FLATPAK = path.expanduser("~/.var/app/" + OLD)
MOST = 800 * 1024 * 1024      # a cache larger than that is made anew


def move_in(name="canzone", old="lollypop"):
    """
        Copy Lollypop's library, once
        @param name as str => our folder
        @param old as str => Lollypop's
        @return bool => True if something came
    """
    here = "%s/%s" % (GLib.get_user_data_dir(), name)
    # Whoever has it twice used one of them last
    found = [(path.getmtime(folder + "/lollypop.db"), folder, cache, kept)
             for (folder, cache, kept) in (
                 ("%s/%s" % (GLib.get_user_data_dir(), old),
                  "%s/%s" % (GLib.get_user_cache_dir(), old), ""),
                 ("%s/data/%s" % (FLATPAK, old), "%s/cache/%s" % (
                     FLATPAK, old),
                  FLATPAK + "/config/glib-2.0/settings/keyfile"))
             if path.exists(folder + "/lollypop.db")]
    if path.exists(here + "/lollypop.db") or not found:
        return False
    (date, there, cache, kept) = max(found)
    # Into a folder beside it first: half a library is worse than none
    new = here + ".new"
    if path.exists(new):
        rmtree(new)
    makedirs(new)
    for entry in listdir(there):
        (source, target) = (there + "/" + entry, new + "/" + entry)
        if entry.endswith(".db"):
            copy_database(source, target)
        elif entry in ("albums_web", "python") or entry.endswith(
                (".db-wal", ".db-shm", ".db-journal")):
            continue
        else:
            # A picture less is no reason not to start
            try:
                if path.isdir(source):
                    copytree(source, target, ignore_dangling_symlinks=True)
                else:
                    copy2(source, target)
            except (OSError, Error) as e:
                print("Canzone: not everything of %s came along: %s" % (
                    entry, e))
    if path.exists(here):
        # Made empty by a start that found nothing to copy
        rename(here, "%s.before-%d" % (here, GLib.get_real_time() / 1e6))
    rename(new, here)
    if path.isdir(cache) and size_of(cache) < MOST and not path.exists(
            "%s/%s" % (GLib.get_user_cache_dir(), name)):
        try:
            copytree(cache, "%s/%s" % (GLib.get_user_cache_dir(), name),
                     ignore_dangling_symlinks=True)
        except (OSError, Error) as e:
            print("Canzone: some covers have to be made anew: %s" % e)
    with open(here + "/moved-in", "w") as f:
        f.write("settings\n%s\n" % kept)
    return True


def move_settings(settings, folder):
    """
        Take over the preferences, the start after the library came
        @param settings as Gio.Settings => ours
        @param folder as str => where a description of Lollypop's lies
        @return int => how many
    """
    note = "%s/canzone/moved-in" % GLib.get_user_data_dir()
    said = open(note).read().split("\n") if path.exists(note) else [""]
    if said[0] != "settings":
        return 0
    count = 0
    try:
        source = Gio.SettingsSchemaSource.new_from_directory(
            folder + "/lollypop-schema",
            Gio.SettingsSchemaSource.get_default(), True)
        theirs = source.lookup(OLD, False)
        ours = settings.get_property("settings-schema")
        backend = Gio.keyfile_settings_backend_new(said[1], "/", None)\
            if len(said) > 1 and path.exists(said[1]) else None
        old = Gio.Settings.new_full(theirs, backend, None)
        for key in theirs.list_keys():
            value = old.get_user_value(key)
            if value is not None and key not in NOT_ASKED and\
                    ours.has_key(key):  # noqa: W601
                settings.set_value(key, value)
                count += 1
        Gio.Settings.sync()
    finally:
        with open(note, "w") as f:
            f.write("done, %d preferences\n" % count)
    return count


def copy_database(source, target):
    """
        Copy a database as it is at this moment, even if someone uses it
        @param source as str
        @param target as str
    """
    old = sqlite3.connect("file:%s?mode=ro" % GLib.uri_escape_string(
        source, "/", True), uri=True)
    new = sqlite3.connect(target)
    try:
        old.backup(new)
    finally:
        old.close()
        new.close()


def size_of(folder):
    """
        How large a folder is
        @param folder as str
        @return int => bytes
    """
    return sum(path.getsize(path.join(d, f)) for (d, ds, fs) in walk(folder)
               for f in fs if path.exists(path.join(d, f)))
