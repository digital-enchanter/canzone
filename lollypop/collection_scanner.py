# Copyright (c) 2014-2021 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
# Copyright (c) 2019 Jordi Romera <jordiromera@users.sourceforge.net>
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

from collections import deque
from datetime import datetime
from gettext import gettext as _

import json
import os
import re
from gi.repository import GLib, GObject, Gio

from gi.repository.Gio import FILE_ATTRIBUTE_STANDARD_NAME, \
                              FILE_ATTRIBUTE_STANDARD_TYPE, \
                              FILE_ATTRIBUTE_STANDARD_IS_HIDDEN,\
                              FILE_ATTRIBUTE_STANDARD_IS_SYMLINK,\
                              FILE_ATTRIBUTE_STANDARD_SYMLINK_TARGET,\
                              FILE_ATTRIBUTE_STANDARD_SIZE,\
                              FILE_ATTRIBUTE_TIME_MODIFIED,\
                              FILE_ATTRIBUTE_STANDARD_CONTENT_TYPE,\
                              FILE_ATTRIBUTE_ID_FILE,\
                              FILE_ATTRIBUTE_ID_FILESYSTEM

from time import time, monotonic
from queue import Empty, Queue
from threading import Event, RLock, current_thread
from urllib.parse import unquote, urlparse
from multiprocessing import cpu_count

from lollypop.collection_item import CollectionItem
from lollypop.inotify import Inotify
from lollypop.define import App, ScanType, Type, StorageType, ScanUpdate
from lollypop.define import FileType, LovedFlags, LOLLYPOP_DATA_PATH
from lollypop.sqlcursor import SqlCursor
from lollypop.tagreader import TagReader, Discoverer
from lollypop import wall_names, wall_tags
from lollypop.logger import Logger
from lollypop.wall_theme import NAME
from lollypop.database_history import History, Stats
from lollypop.objects_track import Track
from lollypop.utils_file import is_audio, get_mtime, get_file_type
from lollypop.utils_album import tracks_to_albums
from lollypop.utils import emit_signal, profile
from lollypop.utils import get_lollypop_album_id, get_lollypop_track_id


SCAN_QUERY_INFO = "{},{},{},{},{},{},{},{},{}".format(
                                       FILE_ATTRIBUTE_STANDARD_NAME,
                                       FILE_ATTRIBUTE_STANDARD_TYPE,
                                       FILE_ATTRIBUTE_STANDARD_SIZE,
                                       FILE_ATTRIBUTE_STANDARD_IS_HIDDEN,
                                       FILE_ATTRIBUTE_STANDARD_IS_SYMLINK,
                                       FILE_ATTRIBUTE_STANDARD_SYMLINK_TARGET,
                                       FILE_ATTRIBUTE_TIME_MODIFIED,
                                       FILE_ATTRIBUTE_ID_FILE,
                                       FILE_ATTRIBUTE_ID_FILESYSTEM)

# The folders below the music folders on which another drive was seen, with
# something on it: a card, a network folder, a link to either
DRIVES = LOLLYPOP_DATA_PATH + "/drives.json"

PATIENCE = 60       # seconds for one file: then it is left alone
# A file written to in its last seconds may still be in the middle of being
# copied: what is read of it is read once more when it stands still
YOUNG = 5
UNSURE = -1         # noted as the size of such a file
MOST_LOST = 8       # so many that never answer, and the drive is gone

MUSIC = re.compile(r"\.(mp3|flac|wav|m4a|m4b|mp4|ogg|oga|opus|aac|wma|ape|wv|"
                   r"aiff?|mka|mpc|dsf|dff|tta|spx|webm)$", re.I)


def is_aside(name, is_folder=True):
    """
        Is something hidden no music? What programs keep for themselves is
        called ".Trash-1000", ".stversions" or "._Song.mp3", and what a list
        in its folder hides has no dot. But "...And Justice for All" and
        ".38 Special" are records. And ".01 Song.flac.Xy12Zq" is a file that
        is still being copied
        @param name as str => of a file or folder that is hidden
        @param is_folder as bool
        @return bool
    """
    return name[:1] != "." or name[1:2].isalpha() or name[1:2] == "_" or\
        not is_folder and MUSIC.search(name) is None


def under(folder):
    """
        How the address of whatever lies in a folder begins
        @param folder as str => uri
        @return str
    """
    return folder.rstrip("/") + "/"


def readable(name):
    """
        A file's name as text: old ones aren't always UTF-8
        @param name as str => bytes that are no text are stand-ins in it
        @return str
    """
    return name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def name_of(uri):
    """
        The file's name in an address
        @param uri as str
        @return str
    """
    return readable(unquote(uri.rsplit("/", 1)[-1],
                            errors="surrogateescape"))


class Run:
    """
        One reading of the library. There is one at a time
    """
    def __init__(self, scan_type, uris):
        """
            Init run
            @param scan_type as ScanType
            @param uris as [str] => folders
        """
        self.scan_type = scan_type
        self.uris = uris
        self.stopped = Event()
        self.files = deque()        # still to be read: (mtime, uri)
        self.tags = Queue()         # read, not saved yet: (uri, tags)
        self.at = {}                # thread: (uri, since when)
        self.lost = set()           # threads that never came back from a file
        self.present = set()        # every file there is
        self.sizes = {}             # and how large each is
        self.walked = 0             # when that was seen
        self.known = {}             # uri: (number, size) in the library
        self.to_note = []           # (size, number) of songs that had none
        self.young = set()          # folders with files still written to
        self.songs = None           # see CollectionScanner.__find_moved()
        self.albums = set()         # those whose songs were read or left
        self.notified = set()
        self.has_changed = False
        self.count = 0
        self.total = 1
        self.fraction = 0


class CollectionScanner(GObject.GObject, TagReader):
    """
        Scan user music collection
    """
    __gsignals__ = {
        "scan-finished": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
        "updated": (GObject.SignalFlags.RUN_FIRST, None,
                    (GObject.TYPE_PYOBJECT, int))
    }

    def __init__(self):
        """
            Init collection scanner
        """
        GObject.GObject.__init__(self)
        self.__run = None
        self.__next = None
        # Whoever saves songs has the library for itself: a reading, or a
        # file that somebody opens meanwhile
        self.__saving = RLock()
        self.__pending_new_artist_ids = []
        # See __artists_together()
        self.__sums = {}
        self.__history = History()
        # What is away today. See __is_away_below()
        self.__away_roots = ()
        self.__away = {}
        self.__away_tops = set()
        # Folders that a look passed over: they were walked under another
        # address. {as it was passed over: as it was walked}, see under()
        self.__passed = {}
        self.__drives = {}
        # Folders to look into once more, and the clock that waits for it
        self.__again = set()
        self.__again_id = None
        try:
            with open(DRIVES, encoding="utf-8") as f:
                self.__drives = dict(json.load(f))
        except (OSError, ValueError):
            pass
        self.kept_dates = {}
        self.__disable_compilations = not App().settings.get_value(
                "show-compilations")
        if App().settings.get_value("auto-update"):
            self.__inotify = Inotify()
        else:
            self.__inotify = None
        App().albums.update_max_count()

    def update(self, scan_type, uris=[]):
        """
            Update database
            @param scan_type as ScanType
            @param uris as [str]
        """
        self.__disable_compilations = not App().settings.get_value(
                "show-compilations")
        if scan_type == ScanType.EXTERNAL:
            # A file somebody opens doesn't wait for a reading that goes on
            if uris:
                App().task_helper.run(self.__open, list(uris))
            return
        if self.is_locked():
            # One at a time, and none is broken off: what is asked meanwhile
            # comes after it
            (waits, more) = self.__next or (scan_type, [])
            if ScanType.FULL in (waits, scan_type):
                self.__next = (ScanType.FULL, [])
            else:
                self.__next = (scan_type,
                               more + [u for u in uris if u not in more])
            return
        if scan_type == ScanType.FULL:
            uris = App().settings.get_music_uris()
        if not uris:
            return
        App().lookup_action("update_db").set_enabled(False)
        App().window.container.progress.add(self)
        App().window.container.progress.set_fraction(0, self)
        Logger.info("Scan started")
        self.__run = Run(scan_type, list(uris))
        # Launch scan in a separate thread
        App().task_helper.run(self.__scan, self.__run)

    def save_album(self, item):
        """
            Add album to DB
            @param item as CollectionItem
        """
        Logger.debug("CollectionScanner::save_album(): "
                     "Add album artists %s" % item.album_artists)
        (item.new_album_artist_ids,
         item.album_artist_ids) = self.add_artists(item.album_artists,
                                                   item.aa_sortnames,
                                                   item.mb_album_artist_id)
        # We handle artists already created by any previous save_track()
        for artist_id in item.album_artist_ids:
            if artist_id in self.__pending_new_artist_ids:
                item.new_album_artist_ids.append(artist_id)
                self.__pending_new_artist_ids.remove(artist_id)

        item.lp_album_id = get_lollypop_album_id(item.album_name,
                                                 item.album_artists,
                                                 item.year,
                                                 item.mb_album_id)
        Logger.debug("CollectionScanner::save_track(): Add album: "
                     "%s, %s" % (item.album_name, item.album_artist_ids))
        (item.new_album, item.album_id) = self.add_album(
                                               item.album_name,
                                               item.mb_album_id,
                                               item.lp_album_id,
                                               item.album_artist_ids,
                                               item.uri,
                                               item.album_loved,
                                               item.album_pop,
                                               item.album_rate,
                                               item.album_synced,
                                               item.album_mtime,
                                               item.storage_type,
                                               item.year)
        if item.year is not None:
            App().albums.set_year(item.album_id, item.year)
            App().albums.set_timestamp(item.album_id, item.timestamp)

    def save_track(self, item, track_id=None):
        """
            Add track to DB
            @param item as CollectionItem
            @param track_id as int/None => the number it had
        """
        Logger.debug(
            "CollectionScanner::save_track(): Add artists %s" % item.artists)
        (item.new_artist_ids,
         item.artist_ids) = self.add_artists(item.artists,
                                             item.a_sortnames,
                                             item.mb_artist_id)

        self.__pending_new_artist_ids += item.new_artist_ids
        missing_artist_ids = list(
            set(item.album_artist_ids) - set(item.artist_ids))
        # Special case for broken tags
        # If all artist album tags are missing
        # Can't do more because don't want to break split album behaviour
        if len(missing_artist_ids) == len(item.album_artist_ids):
            item.artist_ids += missing_artist_ids

        if item.genres is None:
            (item.new_genre_ids, item.genre_ids) = ([], [Type.WEB])
        else:
            (item.new_genre_ids, item.genre_ids) = self.add_genres(item.genres)

        item.lp_track_id = get_lollypop_track_id(item.track_name,
                                                 item.artists,
                                                 item.album_name,
                                                 item.mb_track_id)

        if track_id is not None:
            # It may stand anywhere among the songs of its record
            self.__sums.pop(item.album_id, None)
        # Add track to db
        Logger.debug("CollectionScanner::save_track(): Add track")
        item.track_id = App().tracks.add(item.track_name,
                                         item.uri,
                                         item.duration,
                                         item.tracknumber,
                                         item.discnumber,
                                         item.discname,
                                         item.album_id,
                                         item.original_year,
                                         item.original_timestamp,
                                         item.track_pop,
                                         item.track_rate,
                                         item.track_loved,
                                         item.track_ltime,
                                         item.track_mtime,
                                         item.mb_track_id,
                                         item.lp_track_id,
                                         item.bpm,
                                         item.storage_type,
                                         track_id,
                                         item.size)
        Logger.debug("CollectionScanner::save_track(): Update track")
        self.update_track(item)
        Logger.debug("CollectionScanner::save_track(): Update album")
        self.update_album(item)

    def update_album(self, item):
        """
            Update album artists based on album-artist and artist tags
            This code auto handle compilations: empty "album artist" with
            different artists
            @param item as CollectionItem
        """
        if item.album_artist_ids and not item.compilation:
            App().albums.set_artist_ids(item.album_id, item.album_artist_ids)
        # Set artist ids based on content
        else:
            if item.compilation:
                new_album_artist_ids = [Type.COMPILATIONS]
            else:
                new_album_artist_ids = self.__artists_together(item)
            App().albums.set_artist_ids(item.album_id, new_album_artist_ids)
            # We handle artists already created by any previous save_track()
            item.new_album_artist_ids = []
            for artist_id in new_album_artist_ids:
                if artist_id in self.__pending_new_artist_ids:
                    item.new_album_artist_ids.append(artist_id)
                    self.__pending_new_artist_ids.remove(artist_id)
        # Update lp_album_id
        lp_album_id = get_lollypop_album_id(item.album_name,
                                            item.album_artists,
                                            item.year,
                                            item.mb_album_id)
        if lp_album_id != item.lp_album_id:
            App().album_art.move(item.lp_album_id, lp_album_id)
            App().albums.set_lp_album_id(item.album_id, lp_album_id)
            item.lp_album_id = lp_album_id
        # Update album genres
        for genre_id in item.genre_ids:
            App().albums.add_genre(item.album_id, genre_id)
        App().cache.clear_durations(item.album_id)

    def update_track(self, item):
        """
            Set track artists/genres
            @param item as CollectionItem
        """
        # Set artists/genres for track
        for artist_id in item.artist_ids:
            App().tracks.add_artist(item.track_id, artist_id)
        for genre_id in item.genre_ids:
            App().tracks.add_genre(item.track_id, genre_id)

    def __artists_together(self, item):
        """
            The artists of a record whose songs name none for it. Its songs
            are summed up once for all that are saved together, and each that
            comes after is counted on: see AlbumsDatabase.sum_artists()
            @param item as CollectionItem => a song that was just saved
            @return [int]
        """
        summed = self.__sums.get(item.album_id)
        if summed is None:
            summed = self.__sums[item.album_id] = App().albums.sum_artists(
                item.album_id)
        else:
            App().albums.add_to_sum(summed, item.track_id,
                                    App().tracks.get_artist_ids(
                                        item.track_id))
        return App().albums.artists_of_sum(summed,
                                           self.__disable_compilations)

    def is_locked(self):
        """
            True if db locked
            @return bool
        """
        return self.__run is not None

    def stop(self):
        """
            Stop scan. Nothing is lost by it: a song is only taken out when
            what was read of it anew is put in
        """
        self.__next = None
        if self.__run is not None:
            self.__run.stopped.set()

    @property
    def inotify(self):
        """
            Get Inotify object
            @return Inotify
        """
        return self.__inotify

#######################
# PRIVATE             #
#######################
    def __update_progress(self, run, more, allowed_diff=0.001):
        """
            Update progress bar status
            @param run as Run
            @param more as int => done since the last time
            @param allowed_diff as float => allows to prevent
                                            main loop flooding
        """
        run.count += more
        new_fraction = min(1, run.count / run.total)
        if new_fraction > run.fraction + allowed_diff:
            run.fraction = new_fraction
            GLib.idle_add(App().window.container.progress.set_fraction,
                          new_fraction, self)

    def __finish(self, items):
        """
            Notify from main thread when scan finished
            @param items as [CollectionItem]
        """
        self.__run = None
        Logger.info("Scan finished")
        App().lookup_action("update_db").set_enabled(True)
        App().window.container.progress.set_fraction(1.0, self)
        emit_signal(self, "scan-finished", [item.track_id for item in items])
        # Update max count value
        App().albums.update_max_count()
        # Update featuring
        App().artists.update_featuring()
        if self.__next is not None:
            (scan_type, uris) = self.__next
            self.__next = None
            GLib.idle_add(self.update, scan_type, uris)

    def __say_away(self, folders):
        """
            A music folder isn't there, or is empty, and songs are known in it
            @param folders as [str]
        """
        names = ", ".join(unquote(f)[7:] if f.startswith("file://") else f
                          for f in folders)
        App().notify.send(NAME, _("Your music isn't there today: %s. Its "
                                  "records stay on the wall.") % names)

    def __add_monitor(self, run, dirs):
        """
            Monitor any change in a list of directory
            @param run as Run
            @param dirs as str or list of directory to be monitored
        """
        if self.__inotify is None:
            return
        # Add monitors on dirs
        for d in dirs:
            # Handle a stop request
            if run.stopped.is_set():
                break
            if d.startswith("file://"):
                self.__inotify.add_monitor(d)

    @profile
    def __get_objects_for_uris(self, run, uris):
        """
            Get all tracks and dirs in uris
            @param run as Run/None => a reading that may be stopped
            @param uris as string
            @return ([(int, str)], [str], [str])
                    ([(mtime, file)], [dir], [stream])
        """
        files = []
        # How large each file is, for a reading
        sizes = {} if run is None else run.sizes
        dirs = []
        streams = []
        walk = deque()
        links = deque()
        seen = {}
        # See __is_away_below(): folders that lie in one that was walked,
        # and those of them that are on another drive than it
        drives = dict(self.__drives)
        (inside, apart) = (set(), set())
        for uri in uris:
            if urlparse(uri).scheme in ["http", "https"]:
                streams.append(uri)
            else:
                walk.append(uri)
        # User do not want internal symlinks
        no_links = App().settings.get_value("ignore-symlinks")
        while walk or links:
            # Handle a stop request
            if run is not None and run.stopped.is_set():
                break
            # What is only linked comes last: a folder is known by its own
            # place, and one that was seen isn't walked again. Links may
            # lead in circles
            uri = walk.popleft() if walk else links.popleft()
            try:
                # Directly add files, walk through directories
                f = Gio.File.new_for_uri(uri)
                info = f.query_info(SCAN_QUERY_INFO,
                                    Gio.FileQueryInfoFlags.NONE,
                                    None)
                if info.get_file_type() == Gio.FileType.REGULAR:
                    # Only happens if files passed as args
                    files.append((get_mtime(info), uri))
                    sizes[uri] = info.get_size()
                    continue
                elif info.get_file_type() != Gio.FileType.DIRECTORY:
                    continue
                own = info.get_attribute_string(FILE_ATTRIBUTE_ID_FILE)
                if own and own in seen or uri.count("/") > 100:
                    if run is not None and own and own in seen and\
                            under(seen[own]) != under(uri):
                        # Songs the library knows under this address have
                        # the other one now
                        self.__passed[under(uri)] = under(seen[own])
                    continue
                seen[own] = uri
                dirs.append(uri)
                drive = info.get_attribute_string(FILE_ATTRIBUTE_ID_FILESYSTEM)
                infos = f.enumerate_children(SCAN_QUERY_INFO,
                                             Gio.FileQueryInfoFlags.NONE,
                                             None)
                is_empty = True
                for info in infos:
                    is_empty = False
                    kind = info.get_file_type()
                    if info.get_is_hidden() and is_aside(
                            info.get_name(), kind == Gio.FileType.DIRECTORY):
                        continue
                    elif info.get_is_symlink() and no_links:
                        continue
                    child_uri = infos.get_child(info).get_uri()
                    if kind == Gio.FileType.DIRECTORY:
                        (links if info.get_is_symlink() else walk).append(
                            child_uri)
                        inside.add(child_uri)
                        if drive and info.get_attribute_string(
                                FILE_ATTRIBUTE_ID_FILESYSTEM) not in (
                                    None, drive):
                            apart.add(child_uri)
                    elif kind == Gio.FileType.REGULAR:
                        # A pipe or a device would never end
                        files.append((get_mtime(info), child_uri))
                        sizes[child_uri] = info.get_size()
                infos.close(None)
                # One that is empty today keeps what is noted of it
                if not is_empty and drive and uri in apart:
                    drives[under(uri)] = drive
                elif not is_empty and uri in inside:
                    drives.pop(under(uri), None)
            except Exception as e:
                Logger.error("CollectionScanner::__get_objects_for_uris(): %s"
                             % e)
        if run is not None and drives != self.__drives:
            self.__drives = drives
            try:
                with open(DRIVES + ".new", "w", encoding="utf-8") as f:
                    json.dump(drives, f, ensure_ascii=False, indent=1)
                os.replace(DRIVES + ".new", DRIVES)
            except OSError as e:
                Logger.warning("CollectionScanner: %s", e)
        return (files, dirs, streams)

    @profile
    def __scan(self, run):
        """
            Scan music collection for music files
            @param run as Run
            @thread safe
        """
        items = []
        try:
            App().art.clean_rounded()
            (self.__away, self.__passed) = ({}, {})
            self.__away_tops = set()
            (files, dirs, streams) = self.__get_objects_for_uris(
                run, run.uris)
            run.walked = int(time())
            if run.stopped.is_set():
                return
            # Now, not after the reading: what is copied in while a long
            # first reading goes on is noticed, and read after it
            self.__add_monitor(run, dirs)
            run.present = {uri for (mtime, uri) in files}
            # A music folder that isn't there today, or is empty, is a drive
            # that is away: its songs stay in the library
            roots = [under(uri) for uri in App().settings.get_music_uris()]
            away = [root for root in roots if self.__is_away(run, root)]
            self.__away_roots = tuple(away)
            known = App().tracks.get_uris()
            missed = [root for root in away
                      if any(uri.startswith(root) for uri in known)]
            if missed and run.scan_type == ScanType.FULL:
                GLib.idle_add(self.__say_away, missed)
            mtimes = App().tracks.get_mtimes()
            run.known = App().tracks.get_sizes()
            files.sort(reverse=True)
            run.files.extend(files)
            # * 2 => Scan + Save
            run.total = len(files) * 2 + 1
            # Min: 1 thread, Max: 5 threads
            readers = [App().task_helper.run(self.__read_files, run, mtimes)
                       for i in range(max(1, min(5, cpu_count() // 2)))]
            items = self.__save_while_read(run, readers, mtimes)
            self.__note_sizes(run)
            if run.stopped.is_set():
                return
            if run.young:
                GLib.idle_add(self.__look_again, run.young)
            self.__remove_old_tracks(run, known, roots, away)
            self.__tidy(run)
        except Exception as e:
            Logger.warning("CollectionScanner::__scan(): %s", e)
        finally:
            GLib.idle_add(self.__finish, items)

    def __is_away(self, run, root):
        """
            True if there is no music in a music folder
            @param run as Run
            @param root as str => see under()
            @return bool
        """
        if any(uri.startswith(root) for uri in run.present):
            return False
        elif run.scan_type == ScanType.FULL:
            return True
        # Only some folders were walked
        try:
            infos = Gio.File.new_for_uri(root).enumerate_children(
                FILE_ATTRIBUTE_STANDARD_NAME, Gio.FileQueryInfoFlags.NONE,
                None)
            is_empty = infos.next_file(None) is None
            infos.close(None)
            return is_empty
        except GLib.Error:
            return True

    def __note_sizes(self, run):
        """
            Note how large the files are whose songs were read before sizes
            were noted: once, after the update, and nothing is read for it
            @param run as Run
        """
        if not run.to_note:
            return
        with self.__saving:
            SqlCursor.add(App().db)
            try:
                App().tracks.set_sizes(run.to_note)
            except Exception as e:
                Logger.warning("CollectionScanner::__note_sizes(): %s", e)
            finally:
                SqlCursor.remove(App().db)

    def __look_again(self, folders=None):
        """
            Files were still being written to: look into their folders once
            more when they may stand still. One clock, whoever asks
            @param folders as {str}/None => None: the clock has run
            @return bool
        """
        if folders is None:
            (folders, self.__again) = (sorted(self.__again), set())
            self.__again_id = None
            self.update(ScanType.NEW_FILES, folders)
            return False
        self.__again |= folders
        if self.__again_id is None:
            self.__again_id = GLib.timeout_add_seconds(YOUNG + 1,
                                                       self.__look_again)
        return False

    def __scan_to_handle(self, uri):
        """
            Check if file has to be handle by scanner
            @param f as Gio.File
            @return bool
        """
        try:
            file_type = get_file_type(uri)
            # Get file type using Gio (slower)
            if file_type == FileType.UNKNOWN:
                f = Gio.File.new_for_uri(uri)
                info = f.query_info(FILE_ATTRIBUTE_STANDARD_CONTENT_TYPE,
                                    Gio.FileQueryInfoFlags.NONE)
                if is_audio(info):
                    file_type = FileType.AUDIO
            return file_type == FileType.AUDIO
        except Exception as e:
            Logger.error("CollectionScanner::__scan_to_handle(): %s" % e)
        return False

    def __read_files(self, run, mtimes):
        """
            Read new and changed files, one after the other
            @param run as Run
            @param mtimes as {str: int} => what the library has
            @thread safe
        """
        discoverer = Discoverer()
        me = current_thread()
        while not run.stopped.is_set() and me not in run.lost:
            try:
                (mtime, uri) = run.files.popleft()
            except IndexError:
                break
            came = mtimes.get(uri)
            size = run.sizes.get(uri)
            (number, noted) = run.known.get(uri, (None, None))
            is_young = 0 <= run.walked - mtime < YOUNG
            if came is not None and mtime <= came and noted in (None, size):
                # As it was when it was read
                if noted is None and number is not None and size is not None:
                    run.to_note.append((size, number))
                self.__update_progress(run, 2, 0.1)
                continue
            elif came is not None and noted == UNSURE and is_young:
                # Still written to: not read again and again meanwhile
                run.young.add(uri.rsplit("/", 1)[0])
                self.__update_progress(run, 2, 0.1)
                continue
            run.at[me] = (uri, monotonic())
            try:
                if self.__scan_to_handle(uri):
                    # Do not use mtime if not intial scan
                    if mtimes:
                        # A song only named anew keeps its old date, and so
                        # does one that is read again for its size alone.
                        # And one from the future isn't read again and again
                        mtime = self.kept_dates.pop(
                            uri, came if came is not None and mtime <= came
                            else max(mtime, int(time())))
                    tags = self.__get_tags(discoverer, uri, mtime)
                    tags["size"] = UNSURE if is_young else size
                    if is_young:
                        run.young.add(uri.rsplit("/", 1)[0])
                    run.tags.put((uri, tags))
                    self.__update_progress(run, 1)
                else:
                    self.__update_progress(run, 2, 0.1)
            except Exception as e:
                Logger.error("Scanning file: %s, %s" % (uri, e))
        run.at.pop(me, None)

    def __save_while_read(self, run, readers, mtimes):
        """
            Put what is read into the library, a few songs at a time: the
            first covers hang soon, and nobody waits for the last file
            @param run as Run
            @param readers as [Thread]
            @param mtimes as {str: int}
            @return [CollectionItem]
        """
        items = []
        while not run.stopped.is_set():
            ready = []
            try:
                ready.append(run.tags.get(timeout=0.2))
                while len(ready) < 40:
                    ready.append(run.tags.get_nowait())
            except Empty:
                pass
            if ready:
                items += self.__save_in_db(run, ready, StorageType.COLLECTION)
                self.__update_progress(run, len(ready))
            for thread in list(readers):
                (uri, since) = run.at.get(thread, ("", monotonic()))
                if not thread.is_alive():
                    readers.remove(thread)
                elif monotonic() - since > PATIENCE:
                    # A file on a drive that doesn't answer: the others go on
                    # without it
                    Logger.warning("Given up on %s", uri)
                    run.lost.add(thread)
                    readers.remove(thread)
                    if len(run.lost) > MOST_LOST:
                        run.stopped.set()
                    else:
                        readers.append(App().task_helper.run(
                            self.__read_files, run, mtimes))
            if not readers and run.tags.empty():
                break
        return items

    def __save_in_db(self, run, ready, storage_type):
        """
            Save songs into DB
            @param run as Run/None => None: files somebody opened
            @param ready as [(str, {})] => uri and tags
            @param storage_type as StorageType
            @return [CollectionItem]
        """
        items = []
        with self.__saving:
            SqlCursor.add(App().db)
            # What is summed up holds as long as nobody else can write
            self.__sums = {}
            try:
                with SqlCursor(App().db) as sql:
                    sql.execute("BEGIN IMMEDIATE")
                    for (uri, tags) in ready:
                        # All of a song or nothing
                        sql.execute("SAVEPOINT song")
                        try:
                            items.append(self.__add2db(run, uri, tags,
                                                       storage_type))
                        except Exception as e:
                            sql.execute("ROLLBACK TO song")
                            self.__sums = {}
                            Logger.error("Saving file: %s, %s" % (uri, e))
                        sql.execute("RELEASE song")
            finally:
                self.__sums = {}
                SqlCursor.remove(App().db)
        notified = set() if run is None else run.notified
        for item in items:
            if item.album_id not in notified:
                notified.add(item.album_id)
                emit_signal(self, "updated", item, ScanUpdate.ADDED if
                            item.new_album else ScanUpdate.MODIFIED)
        return items

    def __get_stream(self, uri):
        """
            What there is to say of a stream
            @param uri as str => http
            @return {} => see __get_tags()
        """
        parsed = urlparse(uri)
        return {"track_name": parsed.path, "artists": parsed.netloc,
                "genres": None, "album_artists": parsed.netloc,
                "album_name": parsed.netloc, "duration": 0,
                "mb_album_id": "", "mb_track_id": "", "discnumber": 1}

    def __open(self, uris):
        """
            Play what somebody opened: from the library if it is in there.
            Else it comes in, for good if it lies in a music folder, or as a
            guest until the program ends
            @param uris as [str]
            @thread safe
        """
        try:
            discoverer = Discoverer()
            self.__away = {}
            roots = [under(uri) for uri in App().settings.get_music_uris()]
            track_ids = []
            for uri in uris:
                (files, dirs, streams) = self.__get_objects_for_uris(None,
                                                                     [uri])
                if streams and not App().settings.get_value("network-access"):
                    # "The internet" is off in the preferences: then nothing
                    # is played from it either, whoever hands the address
                    # over, the command line or another program
                    Logger.warning("Not opened, the internet is off: %s", uri)
                    streams = []
                ready = [(uri, self.__get_stream(uri)) for uri in streams]
                for (mtime, uri) in sorted(files, key=lambda f: f[1]):
                    track_id = App().tracks.get_id_by_uri(uri)
                    if track_id is not None:
                        track_ids.append(track_id)
                    elif self.__scan_to_handle(uri):
                        ready.append((uri, self.__get_tags(
                            discoverer, uri, max(mtime, int(time())))))
                for (uri, tags) in ready:
                    is_own = any(uri.startswith(root) for root in roots)
                    track_ids += [item.track_id for item in self.__save_in_db(
                        None, [(uri, tags)], StorageType.COLLECTION if is_own
                        else StorageType.EXTERNAL)]
            if track_ids:
                GLib.idle_add(self.__play, track_ids)
        except Exception as e:
            Logger.warning("CollectionScanner::__open(): %s", e)

    def __play(self, track_ids):
        """
            Play songs, in this order
            @param track_ids as [int]
        """
        App().player.play_albums(tracks_to_albums(
            [Track(track_id) for track_id in track_ids]))

    def __remove_old_tracks(self, run, uris, roots, away):
        """
            Remove non existent tracks from DB
            @param run as Run
            @param uris as [str] => what the library had
            @param roots as [str] => the music folders, see under()
            @param away as [str] => those that aren't there today
        """
        gone = []
        walked = tuple(under(uri) for uri in run.uris)
        for uri in uris:
            # Handle a stop request
            if run.stopped.is_set():
                return
            if uri in run.present:
                continue
            root = next((r for r in roots if uri.startswith(r)), None)
            if root is None:
                if run.scan_type == ScanType.FULL:
                    Logger.warning("Removed, not in collection anymore: %s",
                                   uri)
                    gone.append(uri)
            elif root not in away and uri.startswith(walked) and\
                    self.__is_gone(uri):
                Logger.warning("Removed, file has been deleted: %s", uri)
                gone.append(uri)
        if self.__away_tops and run.scan_type == ScanType.FULL:
            GLib.idle_add(self.__say_away, sorted(self.__away_tops))
        for n in range(0, len(gone), 40):
            if run.stopped.is_set():
                return
            with self.__saving:
                SqlCursor.add(App().db)
                SqlCursor.add(self.__history)
                try:
                    for uri in gone[n:n + 40]:
                        self.__take_out(run, uri)
                finally:
                    SqlCursor.remove(self.__history)
                    SqlCursor.remove(App().db)

    def __is_gone(self, uri):
        """
            True if there is no such file for good: it isn't there, and not
            because its drive is away today. Or if it is there, but the look
            that goes on passed its folder over, which it walked under
            another address: then the song has that address now
            @param uri as str
            @return bool
        """
        if self.__passed and uri.startswith(tuple(self.__passed)):
            return True
        return not Gio.File.new_for_uri(uri).query_exists() and\
            not uri.startswith(self.__away_roots) and\
            not self.__is_away_below(uri)

    def __is_away_below(self, uri):
        """
            Is the folder of a song that isn't there on a drive that is away
            today? Going up from it to the first folder that is there: what
            is missing below that one is a link that leads nowhere; or that
            one lies there empty and isn't on the drive it was seen on when
            it had something in it: where a card or a network folder is put.
            A folder somebody emptied is on its drive still: its songs are
            deleted, not away
            @param uri as str
            @return bool
        """
        if not uri.startswith("file://"):
            return False
        folder = uri.rsplit("/", 1)[0]
        if folder not in self.__away:
            is_away = False
            try:
                there = GLib.filename_from_uri(folder)[0]
                missing = None
                while not os.path.exists(there) and\
                        os.path.dirname(there) != there:
                    (missing, there) = (there, os.path.dirname(there))
                top = under(GLib.filename_to_uri(there))
                if missing is None:
                    pass
                elif os.path.islink(missing):
                    (is_away, top) = (True, GLib.filename_to_uri(missing))
                elif self.__drives.get(top):
                    info = Gio.File.new_for_path(there).query_info(
                        FILE_ATTRIBUTE_ID_FILESYSTEM,
                        Gio.FileQueryInfoFlags.NONE, None)
                    is_away = not os.listdir(there) and\
                        info.get_attribute_string(
                            FILE_ATTRIBUTE_ID_FILESYSTEM) != self.__drives[top]
                if is_away:
                    self.__away_tops.add(top)
            except Exception as e:
                Logger.warning("CollectionScanner::__is_away_below(): %s", e)
            self.__away[folder] = is_away
        return self.__away[folder]

    def __take_out(self, run, uri):
        """
            Take a song out of the library, and remember what somebody did
            with it
            @param run as Run
            @param uri as str
        """
        track_id = App().tracks.get_id_by_uri(uri)
        if track_id is None:
            # It moved, and was found again
            return
        (uri, duration, lp_track_id, album_id,
         values) = App().tracks.get_known(track_id)
        stats = Stats(*values)
        if stats.popularity or stats.rate or stats.loved & LovedFlags.LOVED:
            # The same song came in at another place before this one left
            heir = App().tracks.get_heir(track_id, lp_track_id, duration)
            if heir is not None:
                App().tracks.inherit(heir[0], stats)
                self.__follow(uri, heir[1])
        self.__history.add(uri, lp_track_id, name_of(uri), duration, stats)
        App().tracks.remove(track_id)
        run.albums.add(album_id)
        run.has_changed = True

    def __follow(self, old, new):
        """
            A song got another address: what hangs on it comes along
            @param old as str
            @param new as str
        """
        App().playlists.follow(old, new)
        wall_names.follow(old, new)

    def __tidy(self, run):
        """
            Once, after all songs came and went: records, artists and genres
            that nobody has any more
            @param run as Run
        """
        if not run.has_changed and not run.albums:
            return
        with self.__saving:
            SqlCursor.add(App().db)
            try:
                App().tracks.clean(False)
                App().albums.clean(False)
                for album_id in run.albums:
                    if App().albums.get_name(album_id):
                        App().albums.set_genre_ids(
                            album_id,
                            App().tracks.get_album_genre_ids(album_id))
                App().genres.clean(False)
                App().artists.clean(False)
            finally:
                SqlCursor.remove(App().db)
        if run.has_changed:
            emit_signal(self, "updated", CollectionItem(),
                        ScanUpdate.REMOVED)

    def __find_moved(self, run, uri, lp_track_id, duration):
        """
            The song in the library that had another address until now: a
            folder or a file was renamed, or put somewhere else
            @param run as Run
            @param uri as str => a file the library doesn't know
            @param lp_track_id as str
            @param duration as int => ms
            @return (int, str)/None => id and old uri
        """
        if run.songs is None:
            run.songs = {}
            for (track_id, old, ms, lp) in App().tracks.get_addresses():
                if old not in run.present:
                    run.songs.setdefault((ms or 0) // 1000, []).append(
                        (track_id, old, ms or 0, lp))
        found = []
        second = duration // 1000
        for (track_id, old, ms, lp) in [song for s in range(
                second - 1, second + 2) for song in run.songs.get(s, [])]:
            if abs(ms - duration) > 1000:
                continue
            # The same title, artists and album; the same name of the file;
            # the same folder: each counts, and the length alone doesn't
            likeness = 4 * (lp == lp_track_id) +\
                (ms == duration) * (2 * (name_of(old) == name_of(uri)) +
                                    (old.rsplit("/", 1)[0] ==
                                     uri.rsplit("/", 1)[0]))
            if likeness:
                found.append((likeness, track_id, old, ms))
        found.sort(reverse=True)
        found = [song for song in found if self.__is_gone(song[2])]
        if not found or len(found) > 1 and found[0][0] == found[1][0]:
            # Several could be meant: then nobody is
            return None
        (likeness, track_id, old, ms) = found[0]
        run.songs[ms // 1000] = [song for song in run.songs[ms // 1000]
                                 if song[0] != track_id]
        return (track_id, old)

    def __get_tags(self, discoverer, uri, track_mtime):
        """
            Read track tags. The library isn't touched here
            @param discoverer as Discoverer
            @param uri as string
            @param track_mtime as int
            @return {} => what CollectionItem takes
        """
        info = discoverer.get_info(uri)
        tags = info.get_tags()
        name = readable(Gio.File.new_for_uri(uri).get_basename())
        duration = int(info.get_duration() / 1000000)
        Logger.debug("CollectionScanner::add2db(): Read tags")
        title = self.get_title(tags, name)
        version = self.get_version(tags)
        if version != "":
            title += " (%s)" % version
        artists = self.get_artists(tags)
        a_sortnames = self.get_artist_sortnames(tags)
        aa_sortnames = self.get_album_artist_sortnames(tags)
        album_artists = self.get_album_artists(tags)
        album_name = self.get_album_name(tags)
        genres = self.get_genres(tags)
        discnumber = self.get_discnumber(tags)
        discname = self.get_discname(tags)
        tracknumber = self.get_tracknumber(tags, name)
        compilation = self.get_compilation(tags)
        (original_year, original_timestamp) = self.get_original_year(tags)
        (year, timestamp) = self.get_year(tags)
        mb_ids = [self.get_mb_album_id(tags), self.get_mb_track_id(tags),
                  self.get_mb_artist_id(tags),
                  self.get_mb_album_artist_id(tags)]
        # Some files say more than GStreamer hears
        more = wall_tags.read(uri) if wall_tags.is_better(uri) or\
            year is None or not self.has_title(tags) else {}
        if more:
            title = more.get("title", [title])[0]
            album_name = more.get("album", [album_name])[0]
            artists = ";".join(more.get("artists", [artists]))
            album_artists = ";".join(more.get("album_artists",
                                              [album_artists]))
            a_sortnames = ";".join(more.get("artists_sorted", [a_sortnames]))
            aa_sortnames = ";".join(more.get("album_artists_sorted",
                                             [aa_sortnames]))
            genres = ";".join(more.get("genres", [genres]))
            discname = ";".join(more.get("disc_name", [discname]))
            for (what, now) in (("number", tracknumber),
                                ("disc", discnumber)):
                found = re.match(r"\s*(\d{1,6})", more.get(what, [""])[0])
                if found and what == "number":
                    tracknumber = int(found[1]) or now
                elif found:
                    discnumber = int(found[1]) or now
            if "date" in more:
                (year, timestamp) = self.get_date(more["date"][0])
            if "original_date" in more:
                (original_year, original_timestamp) = self.get_date(
                    more["original_date"][0])
            if "compilation" in more:
                compilation = more["compilation"][0].lower() in (
                    "1", "true", "yes")
            for (i, what) in enumerate(("mb_album_id", "mb_track_id",
                                        "mb_artist_id",
                                        "mb_album_artist_id")):
                mb_ids[i] = ";".join(more.get(what, [mb_ids[i]]))
        # What someone put right counts more than what the file says
        right = wall_names.names.get(uri, {})
        title = right.get("name") or title
        if right.get("artists"):
            artists = right["artists"]
            a_sortnames = aa_sortnames = ""
        if right.get("album"):
            album_name = right["album"]
            album_artists = right.get("artists") or album_artists
        (mb_album_id, mb_track_id, mb_artist_id, mb_album_artist_id) = mb_ids
        track_rate = self.get_popm(tags)
        bpm = self.get_bpm(tags)
        compilation = compilation and not self.__disable_compilations
        if year is None:
            (year, timestamp) = (original_year, original_timestamp)
        elif original_year is None:
            (original_year, original_timestamp) = (year, timestamp)
        if right.get("year"):
            (year, timestamp) = (right["year"], int(datetime(
                right["year"], 1, 1).timestamp()))
            (original_year, original_timestamp) = (year, timestamp)
        tracknumber = right.get("number") or tracknumber
        # If no artists tag, use album artist
        if artists == "":
            artists = album_artists
        if App().settings.get_value("import-advanced-artist-tags"):
            composers = self.get_composers(tags)
            conductors = self.get_conductors(tags)
            performers = self.get_performers(tags)
            remixers = self.get_remixers(tags)
            artists += ";%s" % performers if performers != "" else ""
            artists += ";%s" % conductors if conductors != "" else ""
            artists += ";%s" % composers if composers != "" else ""
            artists += ";%s" % remixers if remixers != "" else ""
        if artists == "":
            artists = "Unknown"
        # Reset album tags if we found a compilation
        if compilation:
            album_artists = ""
            mb_album_artist_id = ""
            aa_sortnames = ""
        return {"track_name": title, "artists": artists, "genres": genres,
                "a_sortnames": a_sortnames, "aa_sortnames": aa_sortnames,
                "album_artists": album_artists, "album_name": album_name,
                "discname": discname, "discnumber": discnumber, "year": year,
                "timestamp": timestamp, "original_year": original_year,
                "original_timestamp": original_timestamp,
                "mb_album_id": mb_album_id, "mb_track_id": mb_track_id,
                "mb_artist_id": mb_artist_id,
                "mb_album_artist_id": mb_album_artist_id,
                "tracknumber": tracknumber, "track_rate": track_rate,
                "bpm": bpm, "track_mtime": track_mtime, "duration": duration,
                "compilation": compilation}

    def __add2db(self, run, uri, tags, storage_type):
        """
            Put a song into the library, or in the place of the same song as
            it was before: it keeps its number, its star and its plays, also
            under another address
            @param run as Run/None
            @param uri as str
            @param tags as {} => see __get_tags()
            @param storage_type as StorageType
            @return CollectionItem
        """
        item = CollectionItem(uri=uri, storage_type=storage_type, **tags)
        lp_track_id = get_lollypop_track_id(item.track_name, item.artists,
                                            item.album_name, item.mb_track_id)
        track_id = App().tracks.get_id_by_uri(uri)
        old = None
        if track_id is None and run is not None:
            moved = self.__find_moved(run, uri, lp_track_id, item.duration)
            if moved is not None:
                (track_id, old) = moved
        stats = None
        if track_id is not None:
            (was, duration, lp, album_id,
             values) = App().tracks.get_known(track_id)
            stats = Stats(*values)
            App().tracks.remove(track_id)
            self.__sums.pop(album_id, None)
            if run is not None:
                run.albums.add(album_id)
        else:
            stats = self.__history.get(uri, lp_track_id, name_of(uri),
                                       item.duration, self.__is_gone)
        if stats is not None:
            # A rating in the file counts more than the one that is known
            item.track_rate = item.track_rate or stats.rate
            item.track_pop = stats.popularity
            item.track_ltime = stats.ltime
            item.track_loved = stats.loved
            item.album_loved = stats.album_loved
            item.album_pop = stats.album_popularity
            item.album_rate = stats.album_rate
            item.album_mtime = stats.mtime
        item.album_mtime = item.album_mtime or item.track_mtime
        self.save_album(item)
        self.save_track(item, track_id)
        if old is not None:
            Logger.info("Moved: %s -> %s", old, uri)
            self.__follow(old, uri)
        return item
