# Copyright (c) 2014-2021 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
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

from gi.repository import Gio, GLib
from time import monotonic

from lollypop.define import App, FileType, ScanType
from lollypop.utils_file import get_file_type, is_audio
from lollypop.logger import Logger


SCAN_QUERY_INFO = "standard::type,standard::content-type"


class Inotify:
    """
        Inotify support
    """
    # 2 seconds of rest before updating database, but not later than 20
    # seconds after the first change: somebody may be copying for hours
    __TIMEOUT = 2000
    __LATEST = 20

    def __init__(self):
        """
            Init inode notification
        """
        self.__monitors = {}
        self.__collection_timeout_id = None
        self.__disable_timeout_id = None
        self.__changed = set()
        self.__since = 0

    def add_monitor(self, uri):
        """
            Add a monitor for uri
            @param uri as string
        """
        # Check if there is already a monitor for this uri
        if uri in self.__monitors.keys():
            return
        try:
            f = Gio.File.new_for_uri(uri)
            monitor = f.monitor_directory(Gio.FileMonitorFlags.NONE,
                                          None)
            if monitor is not None:
                monitor.connect("changed", self.__on_dir_changed)
                self.__monitors[uri] = monitor
        except Exception as e:
            Logger.error("Inotify::add_monitor(): %s" % e)

    def disable(self, timeout=10000):
        """
            Disable inotify for timeout
            @param timeout as int
        """
        def on_timeout():
            self.__disable_timeout_id = None
        if self.__collection_timeout_id is not None:
            GLib.source_remove(self.__collection_timeout_id)
            self.__collection_timeout_id = None
        if self.__disable_timeout_id is not None:
            GLib.source_remove(self.__disable_timeout_id)
        self.__disable_timeout_id = GLib.timeout_add(timeout, on_timeout)

#######################
# PRIVATE             #
#######################
    def __is_music(self, f):
        """
            Does it matter to the library that this one changed?
            @param f as Gio.File
            @return bool
        """
        file_type = get_file_type(f.get_uri())
        if file_type != FileType.UNKNOWN:
            return file_type == FileType.AUDIO
        try:
            info = f.query_info(SCAN_QUERY_INFO, Gio.FileQueryInfoFlags.NONE,
                                None)
            return info.get_file_type() == Gio.FileType.DIRECTORY or\
                is_audio(info)
        except GLib.Error:
            # It is gone, and may have been a folder
            return True

    def __on_dir_changed(self, monitor, changed_file, other_file, event):
        """
            Remember which folder changed, and read all of them together
            once it is quiet
            @param monitor as Gio.FileMonitor
            @param changed_file as Gio.File/None
            @param other_file as Gio.File/None
            @param event as Gio.FileMonitorEvent
        """
        if self.__disable_timeout_id is not None:
            return
        try:
            changed_uri = changed_file.get_uri()
            # Do not monitor our self
            if self.__monitors.get(changed_uri) == monitor or\
                    not self.__is_music(changed_file):
                return
            parent = changed_file.get_parent()
            if not self.__changed:
                self.__since = monotonic()
            self.__changed.add(changed_uri if parent is None else
                               parent.get_uri())
            if self.__collection_timeout_id is not None:
                if monotonic() - self.__since > self.__LATEST:
                    return
                GLib.source_remove(self.__collection_timeout_id)
            self.__collection_timeout_id = GLib.timeout_add(
                                             self.__TIMEOUT,
                                             self.__run_collection_update)
        except Exception as e:
            Logger.error("Inotify::__on_dir_changed(): %s", e)

    def __run_collection_update(self):
        """
            Run a collection update. If one goes on, this comes after it
        """
        self.__collection_timeout_id = None
        (uris, self.__changed) = (sorted(self.__changed), set())
        App().scanner.update(ScanType.NEW_FILES, uris)
