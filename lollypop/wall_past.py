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

from json import dump, load
from os import path, replace
from time import time

from lollypop.define import App, LOLLYPOP_DATA_PATH
from lollypop.logger import Logger
from lollypop.sqlcursor import SqlCursor

PLAYED = LOLLYPOP_DATA_PATH + "/played.json"
KEPT = 120
HEARD = 5         # seconds before a song counts as played


class Past:
    """
        What played before this song, the newest last. It is what the line
        shows on its left, and it outlives a restart
    """

    def __init__(self):
        """
            Init past
        """
        self.__songs = []
        self.__current = None
        try:
            if path.exists(PLAYED):
                with open(PLAYED) as f:
                    self.__songs = [(str(uri), int(at))
                                    for (uri, at) in load(f)][-KEPT:]
            else:
                self.__songs = self.__from_library()
        except Exception as e:
            Logger.error("Past::__init__(): %s", e)

    def start(self, uri):
        """
            Another song starts: the one before it now belongs to the past
            @param uri as str/None
        """
        before = self.__current
        if before is not None and before[0] == uri:
            return
        self.__current = (uri, int(time())) if uri else None
        if before is not None and time() - before[1] >= HEARD:
            self.__songs.append(before)
            del self.__songs[:-KEPT]
            self.__save()

    def cut(self, at):
        """
            Go back to a song: it and what came after it are no longer past.
            What plays now comes after them, so it doesn't become past either
            @param at as int => place in the past
            @return [str] => their uris
        """
        songs = self.__songs[at:]
        self.__songs = self.__songs[:at]
        self.__current = None
        self.__save()
        return [uri for (uri, at) in songs]

    @property
    def songs(self):
        """
            What played, the newest last
            @return [(str, int)] => uri, when it started
        """
        return list(self.__songs)

#######################
# PRIVATE             #
#######################
    def __from_library(self):
        """
            At the very first start: what the library remembers
            @return [(str, int)]
        """
        with SqlCursor(App().db) as sql:
            return [(uri, int(at)) for (uri, at) in sql.execute(
                "SELECT uri, ltime FROM tracks WHERE ltime>0\
                 ORDER BY ltime DESC LIMIT 40")][::-1]

    def __save(self):
        """
            Keep the past
        """
        try:
            with open(PLAYED + ".new", "w") as f:
                dump(self.__songs, f)
            replace(PLAYED + ".new", PLAYED)
        except Exception as e:
            Logger.error("Past::__save(): %s", e)
