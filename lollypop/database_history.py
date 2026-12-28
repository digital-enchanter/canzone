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

from gi.repository import GLib

from collections import namedtuple
import sqlite3
from threading import Lock

from lollypop.sqlcursor import SqlCursor


# What somebody did with a song and its record
Stats = namedtuple("Stats", "popularity rate ltime mtime loved album_loved "
                            "album_popularity album_rate")


class History:
    """
        What is known of songs that left the library: stars, plays, dates.
        They get it back when they return
    """
    __LOCAL_PATH = GLib.get_user_data_dir() + "/canzone"
    __DB_PATH = "%s/history.db" % __LOCAL_PATH
    __LIMIT = 1000000  # Delete when limit is reached
    __DELETE = 100     # How many elements to delete
    __create_history = """CREATE TABLE history (
                            id INTEGER PRIMARY KEY,
                            name TEXT NOT NULL,
                            duration INT NOT NULL,
                            ltime INT NOT NULL,
                            popularity INT NOT NULL,
                            rate INT NOT NULL,
                            mtime INT NOT NULL,
                            album_rate INT NOT NULL,
                            loved INT NOT NULL,
                            album_loved INT NOT NULL,
                            album_synced INT NOT NULL,
                            album_popularity INT NOT NULL,
                            uri TEXT NOT NULL DEFAULT '',
                            lp_track_id TEXT NOT NULL DEFAULT '')"""

    def __init__(self):
        """
            Init playlists manager
        """
        self.thread_lock = Lock()
        # Create db schema
        try:
            with SqlCursor(self, True) as sql:
                sql.execute(self.__create_history)
        except:
            pass
        with SqlCursor(self, True) as sql:
            # Since Canzone 1.1 a song is known by its address first. A name
            # and a length aren't enough: "01 - Intro" is many songs
            there = [row[1] for row in
                     sql.execute("PRAGMA table_info(history)")]
            for column in ("uri", "lp_track_id"):
                if column not in there:
                    sql.execute("ALTER TABLE history ADD COLUMN\
                                 %s TEXT NOT NULL DEFAULT ''" % column)
            for (index, columns) in (("history_uri", "uri"),
                                     ("history_song", "lp_track_id"),
                                     ("history_name", "name, duration")):
                sql.execute("CREATE INDEX IF NOT EXISTS %s\
                             ON history(%s)" % (index, columns))
        with SqlCursor(self, True) as sql:
            result = sql.execute("SELECT COUNT(*)\
                                  FROM history")
            v = result.fetchone()
            if v is not None and v[0] > self.__LIMIT:
                sql.execute("DELETE FROM history\
                             WHERE rowid IN (SELECT rowid\
                                             FROM history\
                                             LIMIT %s)" % self.__DELETE)
                sql.execute("VACUUM")

    def add(self, uri, lp_track_id, name, duration, stats):
        """
            Remember a song that leaves
            @param uri as str
            @param lp_track_id as str => its title, artists and album
            @param name as str => of its file
            @param duration as int => ms
            @param stats as Stats
            @thread safe
        """
        values = (name, duration // 1000, stats.popularity, stats.rate,
                  stats.ltime, stats.mtime, stats.loved, stats.album_loved,
                  stats.album_popularity, stats.album_rate, 0, uri,
                  lp_track_id or "")
        with SqlCursor(self, True) as sql:
            found = sql.execute("SELECT rowid FROM history WHERE uri=?",
                                (uri,)).fetchone()
            if found is None:
                # From before 1.1: a line without an address
                found = sql.execute("SELECT rowid FROM history\
                                     WHERE name=? AND duration=? AND uri=''",
                                    values[:2]).fetchone()
            if found is None:
                sql.execute("INSERT INTO history\
                             (name, duration, popularity, rate, ltime, mtime,\
                             loved, album_loved, album_popularity, album_rate,\
                             album_synced, uri, lp_track_id)\
                             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            values)
            else:
                sql.execute("UPDATE history\
                             SET name=?, duration=?, popularity=?, rate=?,\
                             ltime=?, mtime=?, loved=?, album_loved=?,\
                             album_popularity=?, album_rate=?,\
                             album_synced=?, uri=?, lp_track_id=?\
                             WHERE rowid=?", values + (found[0],))

    def get(self, uri, lp_track_id, name, duration, is_gone):
        """
            What is known of a song that comes, or comes back
            @param uri as str
            @param lp_track_id as str
            @param name as str
            @param duration as int => ms
            @param is_gone as function(str) => whether another address is
                   nobody's any more: a song that is still there keeps its own
            @return Stats/None
        """
        columns = "SELECT uri, popularity, rate, ltime, mtime, loved,\
                   album_loved, album_popularity, album_rate FROM history "
        with SqlCursor(self) as sql:
            found = sql.execute(columns + "WHERE uri=?", (uri,)).fetchone()
            if found is not None:
                return Stats(*found[1:])
            for (where, values) in (
                    ("WHERE lp_track_id=? AND abs(duration-?) < 2",
                     (lp_track_id, duration // 1000)),
                    ("WHERE name=? AND duration=?",
                     (name, duration // 1000))):
                rows = [row for row in sql.execute(columns + where, values)
                        if not row[0] or is_gone(row[0])]
                # Several could be meant: then nobody is
                if len(rows) == 1:
                    return Stats(*rows[0][1:])
        return None

    def get_cursor(self):
        """
            Return a new sqlite cursor
        """
        try:
            return sqlite3.connect(self.__DB_PATH, timeout=600.0)
        except:
            exit(-1)

#######################
# PRIVATE             #
#######################
