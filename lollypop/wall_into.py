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

import atexit
import os
from hashlib import md5, sha1
from shutil import copystat
from threading import Event, Lock

from lollypop.define import LOLLYPOP_DATA_PATH
from lollypop.logger import Logger

"""
    Writing into somebody's music file. The file itself is never changed: a
    copy beside it is, is read again and compared with the file, and only then
    takes its place, in one step. A full drive, a folder one may not write in,
    a program that is ended in the middle: the music is as it was, whole.
    Pictures a file has stay in it; only its front cover is replaced
"""

# The copy that is being written, so that a start after a kill finds it
NOTE = LOLLYPOP_DATA_PATH + "/writing-into.txt"
COPY = ".canzone-new-"
WAIT = 5            # seconds the program's end waits for the file in work
PIECE = 1 << 20

# What we can write into, and be sure of: how mutagen calls the kind, and the
# family of its tags
KINDS = {"MP3": "id3", "FLAC": "vorbis", "OggVorbis": "vorbis",
         "OggOpus": "vorbis", "MP4": "mp4", "ASF": "asf"}
# Those that take a cover from us
WITH_COVER = ("MP3", "FLAC", "MP4")
WORDS = ("title", "artist", "album", "date", "tracknumber", "albumartist")
# How each family calls them
RAW = {"id3": dict(zip(WORDS, ("TIT2", "TPE1", "TALB", "TDRC", "TRCK",
                               "TPE2"))),
       "vorbis": {word: word for word in WORDS},
       "mp4": dict(zip(WORDS, ("\xa9nam", "\xa9ART", "\xa9alb", "\xa9day",
                               "trkn", "aART"))),
       "asf": dict(zip(WORDS, ("Title", "Author", "WM/AlbumTitle", "WM/Year",
                               "WM/TrackNumber", "WM/AlbumArtist")))}
FRONT = 3           # the kind of picture that is the front of the sleeve
ASF_HEAD = bytes.fromhex("3026b2758e66cf11a6d900aa0062ce6c")

# One file at a time, whoever writes
writing = Lock()
ending = Event()


class NotTheSame(Exception):
    """
        The changed copy isn't the file plus the change
    """
    pass


class Ending(Exception):
    """
        The program ends: nothing is begun any more
    """
    pass


def kind_of(name):
    """
        What a file is, if names and covers can be written into it
        @param name as str => path
        @return (str, str)/None => mutagen's name for it, family of its tags
    """
    import mutagen
    music = mutagen.File(name)
    kind = type(music).__name__
    return (kind, KINDS[kind]) if kind in KINDS else None


def read(name, kind):
    """
        Everything a file says, in a shape that can be compared
        @param name as str => path
        @param kind as (str, str) => see kind_of()
        @return {} => "length": seconds, "words": {str: [str]},
                "pictures": [(int, str, str, bytes)] => kind, mime, caption,
                "rest": {} => every other tag, "version": int => of ID3
    """
    music = opened(name, kind)
    (family, tags) = (kind[1], music.tags)
    said = {"length": music.info.length, "words": {}, "pictures": [],
            "rest": {}, "version": 4}
    if tags is None:
        return said
    raw = RAW[family]
    if family == "id3":
        said["version"] = tags.version[1]
        for (key, frame) in tags.items():
            if key.startswith("APIC"):
                said["pictures"].append((int(frame.type), frame.mime,
                                         frame.desc, bytes(frame.data)))
            else:
                said["rest"][key] = plain(frame)
        said["rest"]["unknown"] = list(tags.unknown_frames)
        for (word, key) in raw.items():
            if key in tags:
                said["words"][word] = [str(text) for text in tags[key].text]
    elif family == "vorbis":
        said["rest"] = {key.lower(): list(values)
                        for (key, values) in tags.as_dict().items()}
        for picture in getattr(music, "pictures", []):
            said["pictures"].append((picture.type, picture.mime,
                                     picture.desc, bytes(picture.data)))
        said["words"] = {word: list(said["rest"][word]) for word in WORDS
                         if word in said["rest"]}
    elif family == "mp4":
        for (key, value) in tags.items():
            if key == "covr":
                # It has no kinds: the first is the front
                said["pictures"] = [
                    (FRONT if n == 0 else 0, "image/png" if
                     cover.imageformat == cover.FORMAT_PNG else "image/jpeg",
                     "", bytes(cover)) for (n, cover) in enumerate(value)]
            else:
                said["rest"][key] = repr(value)
        for (word, key) in raw.items():
            if key == "trkn" and tags.get(key):
                said["words"][word] = ["%d/%d" % tuple(tags[key][0])
                                       if tags[key][0][1] else
                                       str(tags[key][0][0])]
            elif tags.get(key):
                said["words"][word] = [str(text) for text in tags[key]]
    else:
        for (key, value) in tags.items():
            said["rest"][key] = [repr(one.value) for one in value]
        said["words"] = {word: [str(one) for one in tags[key]]
                         for (word, key) in raw.items() if key in tags}
    return said


def write(name, words, front=None):
    """
        Change what a music file says, by way of a copy
        @param name as str => path; a link is followed to the file
        @param words as {str: [str]} => see WORDS; nothing takes one away
        @param front as [(str, str, bytes)]/None => mime, caption and picture
               of what becomes the front cover; [] takes it away, None leaves
               everything
        @return bool => False if this kind of file can't hold them
        @raise OSError, NotTheSame, Ending => and the file is as it was
    """
    with writing:
        if ending.is_set():
            raise Ending(name)
        name = os.path.realpath(name)
        kind = kind_of(name)
        if kind is None:
            return False
        if not os.access(name, os.W_OK):
            # Somebody took the right to write away on purpose. A new file
            # in its place would go round that
            raise PermissionError("%s may not be written" % name)
        before = read(name, kind)
        words = {word: list(values) for (word, values) in words.items()
                 if word in WORDS and not says(
                     before["words"].get(word, []), alone(
                         values, kind[1], before["version"], word), word)}
        if front is not None:
            front = [tuple(one) for one in front]
            if kind[0] not in WITH_COVER or front == [
                    one[1:] for one in before["pictures"]
                    if one[0] == FRONT]:
                front = None
        if not words and front is None:
            return True
        music = sound(name, kind)
        new = "%s/%s%s" % (os.path.dirname(name), COPY,
                           md5(os.path.basename(name).encode(
                               "utf-8", "surrogateescape")).hexdigest()[:12])
        # An MP3 stays in the version of ID3 it has, which old players need,
        # unless that version can't say all the file says
        versions = [3, 4] if kind[1] == "id3" and before["version"] < 4\
            else [4]
        note(new)
        try:
            for version in versions:
                try:
                    copy(name, new)
                    change(new, kind, words, front, version)
                    compare(before, read(new, kind), words, front, kind[1])
                    if sound(new, kind) != music:
                        raise NotTheSame("%s: the music in the copy is "
                                         "another" % name)
                    break
                except NotTheSame:
                    if version == versions[-1]:
                        raise
            dress(name, new)
            os.replace(new, name)
            sync(os.path.dirname(name))
        finally:
            try:
                os.unlink(new)
            except OSError:
                pass
            note(None)
        return True


def says(now, wanted, word):
    """
        Does a file say this already? "3/12" says 3, "1999-05-01" says 1999
        @param now as [str]
        @param wanted as [str]
        @param word as str
        @return bool
    """
    if word == "tracknumber" and now and wanted:
        return now[0].split("/")[0].strip().lstrip("0") ==\
            wanted[0].strip().lstrip("0")
    elif word == "date" and now and wanted:
        return now[0].strip()[:4] == wanted[0].strip()
    return list(now) == list(wanted)


def opened(name, kind, easy=False):
    """
        A file as mutagen sees it. The copy has no ending to know it by
        @param name as str
        @param kind as (str, str)
        @param easy as bool => with one name for a word in every kind
        @return mutagen.FileType
    """
    import mutagen.asf
    import mutagen.easymp4
    import mutagen.flac
    import mutagen.mp3
    import mutagen.mp4
    import mutagen.oggopus
    import mutagen.oggvorbis
    how = {"id3": mutagen.mp3.EasyMP3 if easy else mutagen.mp3.MP3,
           "mp4": mutagen.easymp4.EasyMP4 if easy else mutagen.mp4.MP4,
           "asf": mutagen.asf.ASF, "FLAC": mutagen.flac.FLAC,
           "OggVorbis": mutagen.oggvorbis.OggVorbis,
           "OggOpus": mutagen.oggopus.OggOpus}
    return how.get(kind[1], how.get(kind[0]))(name)


def plain(frame):
    """
        What a frame of ID3 says, whatever letters it is written in
        @param frame as mutagen.id3.Frame
        @return tuple
    """
    said = []
    for spec in list(frame._framespec) + list(frame._optionalspec):
        if spec.name != "encoding" and hasattr(frame, spec.name):
            value = getattr(frame, spec.name)
            said.append((spec.name, [str(one) for one in value]
                         if isinstance(value, list) else value))
    return tuple(said)


def copy(name, new):
    """
        Copy a file, all of it on the drive before anything else happens
        @param name as str
        @param new as str => what a start that was ended left there goes
    """
    try:
        os.unlink(new)
    except FileNotFoundError:
        pass
    with open(name, "rb") as source:
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                  "wb") as target:
            while True:
                piece = source.read(PIECE)
                if not piece:
                    break
                target.write(piece)


def change(new, kind, words, front, version):
    """
        Write into the copy
        @param new as str
        @param kind as (str, str)
        @param words as {str: [str]}
        @param front as [(str, str, bytes)]/None
        @param version as int => of ID3
    """
    family = kind[1]
    how = {"v2_version": version} if family == "id3" else {}
    if words:
        music = opened(new, kind, True)
        if music.tags is None:
            music.add_tags()
        for (word, values) in words.items():
            key = RAW["asf"][word] if family == "asf" else word
            if values:
                music.tags[key] = alone(values, family, version, word)
            elif key in music.tags:
                del music.tags[key]
        music.save(**how)
    if front is None:
        return
    music = opened(new, kind)
    if music.tags is None:
        music.add_tags()
    if family == "id3":
        from mutagen.id3 import APIC
        for (key, frame) in list(music.tags.items()):
            if key.startswith("APIC") and frame.type == FRONT:
                del music.tags[key]
        for (mime, caption, data) in front:
            # Two pictures with one caption are one to ID3: the second
            # would take the place of the first
            while "APIC:" + caption in music.tags:
                caption += " "
            music.tags.add(APIC(encoding=3, mime=mime, type=FRONT,
                                desc=caption, data=data))
    elif family == "vorbis":
        from mutagen.flac import Picture
        others = [p for p in music.pictures if p.type != FRONT]
        music.clear_pictures()
        for (mime, caption, data) in front:
            cover = Picture()
            (cover.type, cover.mime, cover.desc, cover.data) = (
                FRONT, mime, caption, data)
            music.add_picture(cover)
        for picture in others:
            music.add_picture(picture)
    else:
        from mutagen.mp4 import MP4Cover
        music.tags["covr"] = [
            MP4Cover(data, MP4Cover.FORMAT_PNG if mime == "image/png"
                     else MP4Cover.FORMAT_JPEG)
            for (mime, caption, data) in front] + list(
                music.tags.get("covr", []))[1:]
        if not music.tags["covr"]:
            del music.tags["covr"]
    music.save(**how)


def alone(values, family, version, word):
    """
        Several artists as this kind of file can say them: apart where every
        player reads that, else as one name
        @param values as [str]
        @param family as str
        @param version as int => of ID3
        @param word as str
        @return [str]
    """
    if len(values) > 1 and (word != "artist" or family in ("mp4", "asf") or
                            family == "id3" and version < 4):
        return [", ".join(values)]
    return list(values)


def compare(before, after, words, front, family):
    """
        Is the copy the file and the change, and nothing else?
        @param before as {} => see read()
        @param after as {}
        @param words as {str: [str]}
        @param front as [(str, str, bytes)]/None
        @param family as str
        @raise NotTheSame
    """
    if abs(before["length"] - after["length"]) > 0.05:
        raise NotTheSame("the music is %.2f s long, and was %.2f s" % (
            after["length"], before["length"]))
    for (word, values) in words.items():
        if after["words"].get(word, []) != alone(
                values, family, after["version"], word) and not says(
                after["words"].get(word, []), values, word):
            raise NotTheSame("%s is %s, not %s" % (
                word, after["words"].get(word), values))
    changed = {RAW[family][word] for word in words}
    for key in set(before["rest"]) | set(after["rest"]):
        if key not in changed and\
                before["rest"].get(key) != after["rest"].get(key):
            raise NotTheSame("%s isn't what it was" % key)
    pictures = before["pictures"]
    if front is not None and family == "mp4":
        pictures = [(FRONT if n == 0 else 0,) + one[1:] for (n, one) in
                    enumerate([(FRONT,) + one for one in front] +
                              pictures[1:])]
    elif front is not None:
        pictures = [(FRONT,) + one for one in front] + [
            one for one in pictures if one[0] != FRONT]
    # A caption may have got a space to tell it from another
    (pictures, now) = ([[(one[0], one[1], one[2].rstrip(" "), one[3])
                         for one in some]
                        for some in (pictures, after["pictures"])])
    if pictures != now if family == "mp4" else sorted(pictures) != sorted(
            now):
        raise NotTheSame("the pictures aren't what they should be")


def sound(name, kind):
    """
        A print of the music itself, without anything that is said about it
        @param name as str
        @param kind as (str, str)
        @return str
        @raise NotTheSame => it isn't built as this kind is
    """
    print_ = sha1()
    size = os.path.getsize(name)

    def feed(f, start, end):
        f.seek(start)
        while start < end:
            piece = f.read(min(PIECE, end - start))
            if not piece:
                raise NotTheSame("%s ends too early" % name)
            print_.update(piece)
            start += len(piece)

    with open(name, "rb") as f:
        if kind[1] == "id3" or kind[0] == "FLAC":
            start = 0
            head = f.read(10)
            while head[:3] == b"ID3" and len(head) == 10:
                start += 10 + (10 if head[5] & 0x10 else 0) + sum(
                    (byte & 0x7f) << shift
                    for (byte, shift) in zip(head[6:10], (21, 14, 7, 0)))
                f.seek(start)
                head = f.read(10)
            if kind[0] == "FLAC":
                f.seek(start)
                if f.read(4) != b"fLaC":
                    raise NotTheSame("%s is no FLAC" % name)
                while True:
                    block = f.read(4)
                    if len(block) < 4:
                        raise NotTheSame("%s ends too early" % name)
                    f.seek(int.from_bytes(block[1:], "big"), 1)
                    if block[0] & 0x80:
                        break
                start = f.tell()
            end = size
            if size - start >= 128:
                # The short tag at the end says the names too
                f.seek(size - 128)
                if f.read(3) == b"TAG":
                    end = size - 128
            feed(f, start, end)
        elif kind[1] == "mp4":
            at = 0
            while at + 8 <= size:
                f.seek(at)
                head = f.read(16)
                (length, skip) = (int.from_bytes(head[:4], "big"), 8)
                if length == 1:
                    (length, skip) = (int.from_bytes(head[8:16], "big"), 16)
                elif length == 0:
                    length = size - at
                if length < skip:
                    raise NotTheSame("%s isn't built as an MP4" % name)
                if head[4:8] == b"mdat":
                    feed(f, at + skip, at + length)
                at += length
        elif kind[1] == "vorbis":
            # Ogg: the pages that carry music. Those before them say the
            # names, and all are numbered anew when these get longer
            while True:
                head = f.read(27)
                if len(head) < 27:
                    break
                if head[:4] != b"OggS":
                    raise NotTheSame("%s isn't built as an Ogg" % name)
                data = f.read(sum(f.read(head[26])))
                if head[6:14] != bytes(8):
                    print_.update(head[6:14])
                    print_.update(data)
        else:
            head = f.read(24)
            if head[:16] != ASF_HEAD:
                raise NotTheSame("%s isn't built as a WMA" % name)
            feed(f, int.from_bytes(head[16:24], "little"), size)
    return print_.hexdigest()


def dress(name, new):
    """
        The copy gets the file's rights, owner and date, as far as the system
        lets, and is on the drive for sure before it takes the place
        @param name as str
        @param new as str
    """
    was = os.stat(name)
    copystat(name, new)
    for (owner, group) in ((was.st_uid, was.st_gid), (-1, was.st_gid)):
        try:
            os.chown(new, owner, group)
            break
        except OSError:
            pass
    # A second later than before: it stays where it was among what came in
    # last, and whatever carries the files to the phone still sees a change
    os.utime(new, ns=(was.st_atime_ns, was.st_mtime_ns + 10 ** 9))
    sync(new)


def sync(name):
    """
        Have a file or a folder written to the drive
        @param name as str
    """
    try:
        fd = os.open(name, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        # Some network folders can't: the copy is whole all the same
        pass


def note(new):
    """
        Note the copy that is being written, or that none is
        @param new as str/None
    """
    try:
        left = leftovers() + ([new] if new else [])
        if not left:
            # Nothing in work, nothing left behind: no note, and a start
            # has nothing to look for
            if os.path.exists(NOTE):
                os.unlink(NOTE)
            return
        with open(NOTE + ".new", "w", encoding="utf-8",
                  errors="surrogateescape") as f:
            f.write("".join(one + "\n" for one in left))
            f.flush()
            os.fsync(f.fileno())
        os.replace(NOTE + ".new", NOTE)
    except OSError as e:
        if new:
            raise
        Logger.warning("wall_into.note(): %s", e)


def leftovers():
    """
        Copies that a program which was ended left behind, and that are still
        there or on a drive that is away
        @return [str]
    """
    try:
        with open(NOTE, encoding="utf-8", errors="surrogateescape") as f:
            noted = [line.rstrip("\n") for line in f]
    except OSError:
        return []
    left = []
    for name in noted:
        if not os.path.basename(name).startswith(COPY):
            continue
        if not os.path.isdir(os.path.dirname(name)):
            # Its drive is away today
            left.append(name)
            continue
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        except OSError:
            left.append(name)
    return left


def tidy():
    """
        At a start: take away what a start that was ended in the middle of
        writing left beside a music file. The music file itself is whole
    """
    if os.path.exists(NOTE):
        with writing:
            note(None)


def end():
    """
        The program ends: the file in work is finished if that takes a few
        seconds, and no other is begun. Whatever isn't finished is as it was
    """
    ending.set()
    writing.acquire(timeout=WAIT)


atexit.register(end)
