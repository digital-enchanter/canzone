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

import json
from hashlib import md5
from os import makedirs, path, replace, stat, unlink, utime
from threading import Lock
from time import time
from urllib.parse import unquote

from lollypop.define import LOLLYPOP_DATA_PATH
from lollypop.logger import Logger
from lollypop.wall_desk import which

"""
    What a song is really called, and its cover, where its file says something
    else or nothing. Both are kept here, beside the library, so no music file
    has to change; only if one asks for it they are written into the file too
"""

NAMES = LOLLYPOP_DATA_PATH + "/names.json"
PICTURES = LOLLYPOP_DATA_PATH + "/songs"
CHANGES = LOLLYPOP_DATA_PATH + "/file-changes.jsonl"

TAKEN_BACK = LOLLYPOP_DATA_PATH + "/songs-taken-back.json"
CREDITS = LOLLYPOP_DATA_PATH + "/photographs.json"

names = {}
credits = {}
# A hand and the exchange with the other devices may both note something
noting = Lock()


def load():
    """
        Read the names kept. An entry is {"name", "artists", "album", "year",
        "number"}, each of them only if it differs; a plain text is a name
    """
    for (name, into) in ((NAMES, names), (CREDITS, credits)):
        if not path.exists(name):
            continue
        try:
            with open(name) as f:
                into.update(json.load(f))
        except Exception as e:
            # A comma too many, after somebody put it right by hand: it must
            # not be written over
            aside = "%s.unreadable-%d" % (name, time())
            Logger.error("%s can't be read (%s). It is kept as %s", name, e,
                         aside)
            replace(name, aside)
    for (uri, value) in names.items():
        if isinstance(value, str):
            names[uri] = {"name": value}


def put_credit(artist, credit):
    """
        Note who took an artist's photograph
        @param artist as str
        @param credit as str
    """
    credits[artist] = credit
    with open(CREDITS + ".new", "w") as f:
        json.dump(credits, f, ensure_ascii=False, indent=1)
    replace(CREDITS + ".new", CREDITS)


def put(values):
    """
        Keep names
        @param values as {str: {}/None} => uri: what is right; None forgets it
        @return {str: {}/None} => as it was, to put it back
    """
    before = {uri: names.get(uri) for uri in values}
    for (uri, value) in values.items():
        if value:
            names[uri] = value
        else:
            names.pop(uri, None)
    with open(NAMES + ".new", "w") as f:
        json.dump(names, f, ensure_ascii=False, indent=1)
    replace(NAMES + ".new", NAMES)
    return before


def follow(old, new):
    """
        A song got another address: its right name and its chosen cover come
        along
        @param old as str => uri
        @param new as str
    """
    if old in names:
        put({new: names[old], old: None})
    if path.exists(picture_path(old)) and not path.exists(picture_path(new)):
        replace(picture_path(old), picture_path(new))
    noted = taken_back().get(old)
    if noted is not None:
        note_back(new, noted)
        note_back(old, None)


def picture_path(uri):
    """
        Where the cover chosen for a song is kept
        @param uri as str
        @return str
    """
    return "%s/%s.jpg" % (PICTURES, md5(uri.encode("utf-8")).hexdigest())


def picture_of(uris):
    """
        The cover chosen for one of these songs
        @param uris as [str]
        @return str/None => path
    """
    for uri in uris:
        found = picture_path(uri)
        if path.exists(found):
            return found
    return None


def taken_back():
    """
        The songs whose chosen covers were taken away again: when, and which
        picture it was
        @return {str: [int, str]} => uri: seconds, see which()
    """
    try:
        with open(TAKEN_BACK) as f:
            found = json.load(f)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def note_back(uri, when):
    """
        Note that a song's cover was taken away again, or isn't any more
        @param uri as str
        @param when as [int, str]/None => seconds, and which picture
    """
    with noting:
        noted = taken_back()
        if noted.get(uri) == when:
            return
        noted[uri] = when
        with open(TAKEN_BACK + ".new", "w") as f:
            json.dump({u: at for (u, at) in noted.items() if at}, f,
                      ensure_ascii=False)
        replace(TAKEN_BACK + ".new", TAKEN_BACK)


def put_picture(uri, data, by_hand=True):
    """
        Keep a cover for a song
        @param uri as str
        @param data as bytes/None => None takes it away
        @param by_hand as bool => it was decided here. What another device
               decided is noted there
        @return bytes/None => the one before
    """
    where = picture_path(uri)
    before = None
    if path.exists(where):
        with open(where, "rb") as f:
            before = f.read()
    if data is None:
        if before is not None:
            # The other devices have to hear of it, or it would come back
            if by_hand:
                note_back(uri, [int(time()) + 1, which(before)])
            unlink(where)
        return before
    makedirs(PICTURES, exist_ok=True)
    note_back(uri, None)
    with open(where + ".new", "wb") as f:
        f.write(data)
    replace(where + ".new", where)
    return before


def write_into_file(uri, values, picture=None):
    """
        Write names and a cover into the music file itself. What was there is
        noted in file-changes.jsonl first, so that it can be put back
        @param uri as str
        @param values as {}
        @param picture as bytes/None => a jpeg
        @return bool => False if this kind of file can't hold them
    """
    import mutagen
    name = unquote(uri[7:])
    music = mutagen.File(name, easy=True)
    if music is None or type(music).__name__ in ("WAVE", "AIFF"):
        return False
    if music.tags is None:
        music.add_tags()
    artists = ", ".join((values.get("artists") or "").split(";"))
    wanted = {"title": values.get("name"), "artist": artists, "album": values.get("album"),
              "date": str(values["year"]) if values.get("year") else None,
              "tracknumber": str(values["number"])
              if values.get("number") else None}
    if values.get("album") and artists:
        wanted["albumartist"] = artists
    before = {}
    for (key, value) in wanted.items():
        if value:
            before[key] = list(music.tags.get(key, []))
    with open(CHANGES, "a") as f:
        f.write(json.dumps({"at": int(time()), "file": name,
                            "before": before, "after": {
                                k: v for (k, v) in wanted.items() if v},
                            "picture": picture is not None},
                           ensure_ascii=False) + "\n")
    times = stat(name)
    for (key, value) in wanted.items():
        if value:
            music.tags[key] = [value]
    music.save()
    if picture is not None:
        write_picture(mutagen.File(name), picture)
    # A second later than before: it stays where it was among what came in
    # last, and whatever carries the files to the phone still sees a change
    utime(name, (times.st_atime, times.st_mtime + 1))
    return True


def write_picture(music, picture):
    """
        Write a cover into a file that is open
        @param music as mutagen.FileType
        @param picture as bytes => a jpeg
    """
    kind = type(music).__name__
    if kind == "MP3":
        from mutagen.id3 import APIC
        music.tags.delall("APIC")
        music.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="",
                            data=picture))
    elif kind == "FLAC":
        from mutagen.flac import Picture
        cover = Picture()
        (cover.type, cover.mime, cover.data) = (3, "image/jpeg", picture)
        music.clear_pictures()
        music.add_picture(cover)
    elif kind == "MP4":
        from mutagen.mp4 import MP4Cover
        music.tags["covr"] = [MP4Cover(picture, MP4Cover.FORMAT_JPEG)]
    else:
        return
    music.save()


def has_picture(uri):
    """
        True if a music file brings its own cover
        @param uri as str
        @return bool
    """
    import mutagen
    try:
        music = mutagen.File(unquote(uri[7:]))
    except Exception:
        return False
    if music is None:
        return False
    if getattr(music, "pictures", None):
        return True
    return any(key.startswith("APIC") or key in (
        "covr", "metadata_block_picture") for key in (music.tags or {})
        .keys())


load()
