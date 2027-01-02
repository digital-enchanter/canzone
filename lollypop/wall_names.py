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
from os import makedirs, path, replace, unlink
from threading import Lock
from time import time
from urllib.parse import unquote

from lollypop import wall_into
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
# The front covers that music files had before one was written into them
BEFORE = LOLLYPOP_DATA_PATH + "/songs-before"

TAKEN_BACK = LOLLYPOP_DATA_PATH + "/songs-taken-back.json"
CREDITS = LOLLYPOP_DATA_PATH + "/photographs.json"

names = {}
credits = {}
# A hand, a look through the folders and the exchange with the other devices
# may all note something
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
            with open(name, encoding="utf-8") as f:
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
    with noting:
        credits[artist] = credit
        with open(CREDITS + ".new", "w", encoding="utf-8") as f:
            json.dump(credits, f, ensure_ascii=False, indent=1)
        replace(CREDITS + ".new", CREDITS)


def put(values):
    """
        Keep names
        @param values as {str: {}/None} => uri: what is right; None forgets it
        @return {str: {}/None} => as it was, to put it back
    """
    # A look that finds a moved song notes it from its own thread, while a
    # hand takes a proposal: one after the other, or the file is a mix of both
    with noting:
        before = {uri: names.get(uri) for uri in values}
        for (uri, value) in values.items():
            if value:
                names[uri] = value
            else:
                names.pop(uri, None)
        with open(NAMES + ".new", "w", encoding="utf-8") as f:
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
        with open(TAKEN_BACK, encoding="utf-8") as f:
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
        with open(TAKEN_BACK + ".new", "w", encoding="utf-8") as f:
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


def kind_of_picture(data):
    """
        What kind of picture this is, if it is one a music file can hold
        @param data as bytes/None
        @return str/None => "image/jpeg" or "image/png"
    """
    if data and data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    elif data and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


def write_into_file(uri, values, picture=None):
    """
        Write names and a cover into the music file itself: see wall_into.
        What was there is noted in file-changes.jsonl first, and a front
        cover that is replaced is kept in songs-before/, so that it can be
        put back: take_back()
        @param uri as str
        @param values as {}
        @param picture as bytes/None => a jpeg or a png
        @return bool => False if this kind of file can't hold them
    """
    artists = [one.strip() for one in (values.get("artists") or "").split(
        ";") if one.strip()]
    wanted = {"title": [values.get("name")], "artist": artists,
              "album": [values.get("album")],
              "date": [str(values["year"]) if values.get("year") else None],
              "tracknumber": [str(values["number"])
                              if values.get("number") else None]}
    if values.get("album") and artists:
        wanted["albumartist"] = [", ".join(artists)]
    mime = kind_of_picture(picture)
    return change(uri, {key: value for (key, value) in wanted.items()
                        if value and value[0]},
                  None if mime is None else [(mime, "", picture)])


def take_back(uri):
    """
        Put a music file back as it was before the last thing written into
        it: the names it had, and its own front cover
        @param uri as str
        @return bool => False if nothing is known of it
    """
    name = path.realpath(unquote(uri[7:]))
    last = None
    try:
        with open(CHANGES, encoding="utf-8") as f:
            for line in f:
                try:
                    noted = json.loads(line)
                except ValueError:
                    continue
                if noted.get("file") in (name, unquote(uri[7:])):
                    last = noted
    except OSError:
        pass
    if last is None:
        return False
    front = None
    if "pictures" in last:
        front = []
        for (mime, caption, kept) in last["pictures"]:
            with open("%s/%s" % (BEFORE, kept), "rb") as f:
                front.append((mime, caption, f.read()))
    elif last.get("picture"):
        # Noted by versions 1.2 to 1.4, which kept no picture: only the
        # names can go back
        Logger.warning("The cover %s had isn't kept anywhere", name)
    return change(uri, last["before"], front)


def change(uri, wanted, front):
    """
        Note what a music file says, then change it
        @param uri as str
        @param wanted as {str: [str]} => see wall_into.WORDS; [] takes away
        @param front as [(str, str, bytes)]/None => see wall_into.write()
        @return bool
    """
    name = path.realpath(unquote(uri[7:]))
    kind = wall_into.kind_of(name)
    if kind is None:
        return False
    said = wall_into.read(name, kind)
    fronts = [one[1:] for one in said["pictures"] if one[0] == wall_into.FRONT]
    if front is not None and (kind[0] not in wall_into.WITH_COVER or
                              [tuple(one) for one in front] == fronts):
        front = None
    at = int(time())
    noted = {"at": at, "file": name,
             "before": {key: said["words"].get(key, []) for key in wanted},
             "after": wanted, "picture": front is not None}
    if front is not None:
        noted["pictures"] = []
        makedirs(BEFORE, exist_ok=True)
        for (n, (mime, caption, data)) in enumerate(fronts):
            kept = "%s-%d-%d.%s" % (md5(uri.encode("utf-8")).hexdigest(), at,
                                    n, "png" if mime == "image/png" else "jpg")
            with open("%s/%s" % (BEFORE, kept), "wb") as f:
                f.write(data)
            noted["pictures"].append([mime, caption, kept])
    with noting:
        with open(CHANGES, "a", encoding="utf-8") as f:
            f.write(json.dumps(noted, ensure_ascii=False) + "\n")
    return wall_into.write(name, wanted, front)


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
# What a start that was ended while it wrote left beside a music file
wall_into.tidy()
