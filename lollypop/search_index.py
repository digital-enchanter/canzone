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

from collections import namedtuple
from re import findall
from unicodedata import category, normalize


# Letters that don't come apart into a plain letter and an accent
LETTERS = str.maketrans({"ł": "l", "Ł": "l", "ø": "o", "Ø": "o", "đ": "d",
                         "Đ": "d", "ı": "i", "ß": "ss", "æ": "ae",
                         "Æ": "ae", "œ": "oe", "Œ": "oe", "þ": "th",
                         "ð": "d", "'": None, "’": None, "`": None})
# Before one letter and after another it is the same small sigma
SIGMA = str.maketrans({"ς": "σ"})

Song = namedtuple("Song", "id album_id storage_type title artists album")
Named = namedtuple("Named", "id storage_type name text")


def plain(text):
    """
        Text as plain small words with a space around each, so that
        " swo" is found in it only where a word begins with "swo". The
        phone does the same (core/Song.kt): dev/tests/plain_words.py
        @param text as str
        @return str
    """
    decomposed = normalize("NFKD", (text or "").translate(LETTERS))
    letters = "".join(c for c in decomposed if category(c)[0] != "M")
    return " %s " % " ".join(findall(r"[^\W_]+",
                                     letters.lower().translate(SIGMA)))


def pairs(text):
    """
        Every two neighbouring letters of a text
        @param text as str
        @return set
    """
    return {text[i:i + 2] for i in range(len(text) - 1)}


class SearchIndex:
    """
        The library as plain words, kept in memory

        A song is found when every word typed begins a word of its title, of
        one of its artists or of its album. It knows nothing of windows or of
        the database: rows go in, ids come out.
    """

    def __init__(self, songs, albums, artists):
        """
            Init index
            @param songs as [(id, album id, storage type,
                              title, artists, album)], in playing order
            @param albums as [(id, storage type, name, artists)]
            @param artists as [(id, storage type, name)]
        """
        self.__songs = [Song(i, album_id, storage_type, plain(title),
                             plain(names), plain(album))
                        for (i, album_id, storage_type,
                             title, names, album) in songs]
        self.__albums = [Named(i, storage_type, name,
                               plain(name) + plain(names))
                         for (i, storage_type, name, names) in albums]
        self.__artists = [Named(i, storage_type, name, plain(name))
                          for (i, storage_type, name) in artists]

    def search(self, typed, storage_type, limit=200):
        """
            Search songs, albums and artists
            If nothing fits, search the artist whose name is written most
            like what was typed
            @param typed as str
            @param storage_type as int
            @param limit as int => how many songs at most
            @return ([artist id], [album id], [song id], name used or None)
        """
        found = self.__search(plain(typed).split(), storage_type, limit)
        if any(found):
            return found + (None,)
        name = self.__nearest(typed, storage_type)
        if name is None:
            return found + (None,)
        return self.__search(plain(name).split(),
                             storage_type, limit) + (name,)

#######################
# PRIVATE             #
#######################
    def __search(self, words, storage_type, limit):
        """
            Search everything for words
            @param words as [str]
            @param storage_type as int
            @param limit as int
            @return ([artist id], [album id], [song id])
        """
        if not words:
            return ([], [], [])
        starts = [" " + word for word in words]
        # The artist's own songs first, then the titles, then the mixed ones
        by_artist, by_title, mixed = [], [], []
        for song in self.__songs:
            if not song.storage_type & storage_type:
                continue
            if all(start in song.artists for start in starts):
                by_artist.append(song.id)
            elif all(start in song.title for start in starts):
                by_title.append(song.id)
            elif all(start in song.title or start in song.artists or
                     start in song.album for start in starts):
                mixed.append(song.id)
        return (self.__named(self.__artists, starts, storage_type),
                self.__named(self.__albums, starts, storage_type),
                (by_artist + by_title + mixed)[:limit])

    def __named(self, items, starts, storage_type):
        """
            Get ids of the items whose text has every start
            @param items as [Named]
            @param starts as [str]
            @param storage_type as int
            @return [int]
        """
        return [item.id for item in items
                if item.storage_type & storage_type and
                all(start in item.text for start in starts)]

    def __nearest(self, typed, storage_type):
        """
            Get the artist written most like what was typed
            @param typed as str
            @param storage_type as int
            @return str/None
        """
        typed = plain(typed)
        if len(typed) < 6:
            return None
        wanted = pairs(typed)
        (best, best_name) = (0.55, None)
        for artist in self.__artists:
            if not artist.storage_type & storage_type or\
                    len(artist.text) < 6 or\
                    abs(len(artist.text) - len(typed)) > 5:
                continue
            have = pairs(artist.text)
            score = 2 * len(wanted & have) / (len(wanted) + len(have))
            if score > best:
                (best, best_name) = (score, artist.name)
        return best_name
