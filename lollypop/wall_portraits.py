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

import io
import json
import os
from hashlib import sha1
from time import sleep, time

import numpy as np
from PIL import Image

from lollypop.search_index import plain

"""
    Pictures of the artists in the folder all devices share: a computer may go
    online and lays them there, a phone that may not shows them. One square
    picture an artist, and who took it. Nothing here needs a window
"""

FOLDER = "artists"
SIDE = 512
CREDITS = "credits.json"
AGAIN = 90 * 86400          # s, before somebody without a picture is asked for once more


def key_of(name):
    """
        The name of an artist's file: the phone finds the same one
        @param name as str
        @return str
    """
    return sha1(plain(name).strip().encode("utf-8")).hexdigest()[:20]


def square(image):
    """
        The square part of a photograph where somebody is: where there is
        skin and detail, rather near the middle, and rather high up
        @param image as Image
        @return Image
    """
    (w, h) = image.size
    side = min(w, h)
    if max(w, h) < side * 1.04:
        return image
    scale = 72 / side
    small = image.convert("YCbCr").resize(
        (max(72, round(w * scale)), max(72, round(h * scale))))
    (y, cb, cr) = np.moveaxis(np.asarray(small, dtype=float), 2, 0)
    skin = (y > 50) & (cb > 77) & (cb < 127) & (cr > 134) & (cr < 173)
    (gy, gx) = np.gradient(y)
    detail = np.minimum(np.hypot(gx, gy), 40) / 40
    much = skin * 1.5 + detail
    if w > h:
        line = much.sum(axis=0)
    else:
        # The head is what counts, and heads are at the top
        line = (much * 1.0).sum(axis=1) * np.linspace(
            1.6, .5, much.shape[0])
    sums = np.convolve(line, np.ones(72), "valid")
    places = np.arange(len(sums))
    middle = (len(sums) - 1) / 2 if w > h else 0
    sums = sums * (1 - .22 * np.abs(places - middle) / max(1, len(sums)))
    start = int(sums.argmax() / scale)
    start = min(start, max(w, h) - side)
    return image.crop((start, 0, start + side, side) if w > h else
                      (0, start, side, start + side))


def picture(source):
    """
        A photograph as it lies in the shared folder
        @param source as str/bytes => a file, or what is in it
        @return bytes/None
    """
    try:
        image = Image.open(io.BytesIO(source) if isinstance(source, bytes)
                           else source).convert("RGB")
        if min(image.size) < 120:
            return None
        image = square(image)
        if image.width > SIDE:
            image = image.resize((SIDE, SIDE), Image.LANCZOS)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=82, optimize=True, progressive=True)
        return out.getvalue()
    except Exception:
        return None


class Portraits:
    """
        Keeps the shared pictures in step with the artists of the library
    """

    def __init__(self, shelf, notes, path_of, credit_of=lambda name: None):
        """
            Init portraits
            @param shelf as str/None => the shared hidden folder; None: only
                   this computer
            @param notes as str => our own file: who has none, and since when
            @param path_of as function => an artist's photograph here, or None
            @param credit_of as function => who took it, as far as we know
        """
        self.__credit_of = credit_of
        self.__folder = "%s/%s" % (shelf, FOLDER) if shelf else None
        self.__notes = notes
        self.__path_of = path_of
        self.stopped = False

    def share(self, artists):
        """
            Lay down what is on this computer already
            @param artists as [str]
            @return int => how many were new
        """
        if self.__folder is None:
            return 0
        os.makedirs(self.__folder, exist_ok=True)
        there = set(os.listdir(self.__folder))
        new = 0
        for name in artists:
            if self.stopped:
                break
            source = self.__path_of(name)
            file = key_of(name) + ".jpg"
            if source is None or file in there or\
                    os.path.getsize(source) < 100:
                continue
            data = picture(source)
            if data is not None:
                self.__write(file, data)
                there.add(file)
                new += 1
        # The photographs are free, and their makers' names are the price:
        # also of those that were on this computer before
        self.__note({key_of(name): self.__credit_of(name) for name in artists
                     if key_of(name) + ".jpg" in there and
                     self.__credit_of(name)})
        return new

    def __note(self, credits):
        """
            Lay down who took which picture
            @param credits as {str: str} => by the pictures' keys
        """
        path = "%s/%s" % (self.__folder, CREDITS)
        known = self.__read(path)
        if not known and os.path.exists(path) and os.path.getsize(path) > 2:
            # Half arrived, or two devices wrote at once: to write now would
            # lose all the others. The next round does it; after a day of that
            # it is laid aside, and what this computer knows begins anew
            if time() - os.path.getmtime(path) < 86400:
                return
            os.replace(path, path + ".unreadable")
        if any(known.get(key) != credit for (key, credit) in credits.items()):
            known.update(credits)
            self.__save(path, known)

    def fetch(self, artists, photograph, found):
        """
            Look for those nobody has a picture of yet, the ones with the most
            songs first, slowly: the encyclopaedia is everybody's
            @param artists as [(str, [str])] => names, and songs of theirs
            @param photograph as function => (name, songs): (bytes/None, str)
            @param found as function => (name, bytes, credit)
            @return int => how many were found
        """
        none = self.__read(self.__notes)
        (got, silent) = (0, 0)
        for (name, songs) in artists:
            key = key_of(name)
            if self.__path_of(name) is not None or\
                    time() - none.get(key, 0) < AGAIN:
                continue
            if self.stopped:
                break
            try:
                (data, credit) = photograph(name, songs)
                silent = 0
            except Exception:
                # Nobody answered. After a few of those: another day
                silent += 1
                if silent > 4:
                    break
                continue
            small = picture(data) if data else None
            if small is None:
                none[key] = int(time())
                self.__save(self.__notes, none)
                continue
            found(name, data, credit)
            got += 1
            if self.__folder is None:
                continue
            os.makedirs(self.__folder, exist_ok=True)
            self.__write(key + ".jpg", small)
            self.__note({key: credit} if credit else {})
        return got

    def missing(self, artists):
        """
            Those without a picture that were not asked for lately
            @param artists as [(str, [str])]
            @return int
        """
        none = self.__read(self.__notes)
        return sum(1 for (name, songs) in artists
                   if self.__path_of(name) is None and
                   time() - none.get(key_of(name), 0) > AGAIN)

#######################
# PRIVATE             #
#######################
    def __write(self, name, data):
        """
            Whole or not at all
            @param name as str
            @param data as bytes
        """
        path = "%s/%s" % (self.__folder, name)
        with open(path + "~", "wb") as f:
            f.write(data)
        os.replace(path + "~", path)

    def __read(self, path):
        """
            Read notes
            @param path as str
            @return {}
        """
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def __save(self, path, notes):
        """
            Keep notes
            @param path as str
            @param notes as {}
        """
        with open(path + "~", "w", encoding="utf-8") as f:
            json.dump(notes, f, ensure_ascii=False)
        os.replace(path + "~", path)
