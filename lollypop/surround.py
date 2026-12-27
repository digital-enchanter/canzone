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

from gi.repository import Gst

from os import path
from struct import unpack
from urllib.parse import unquote, urlparse

from lollypop.logger import Logger

"""
    Surround sound in a plain-looking file. Some .wav files say they hold
    ordinary sound but hold DTS, six channels packed for a decoder. Played as
    they are they hiss. Here they are recognised, and handed to the player
    without the wrapping, so that it finds the decoder by itself.
"""

# How a block of DTS begins, in its four ways of writing
MARKS = (b"\xfe\x7f\x01\x80", b"\x7f\xfe\x80\x01",
         b"\xff\x1f\x00\xe8", b"\x1f\xff\xe8\x00")
LONGEST_BLOCK = 16384
known = {}


def find_dts(name):
    """
        Look for DTS inside a .wav file
        @param name as str => path
        @return (int, int)/None => where the sound starts, and its length
    """
    with open(name, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] != b"RIFF" or head[8:] != b"WAVE":
            return None
        while True:
            chunk = f.read(8)
            if len(chunk) < 8:
                return None
            (kind, size) = unpack("<4sI", chunk)
            if kind == b"data":
                break
            f.seek(size + size % 2, 1)
        start = f.tell()
        length = min(size, path.getsize(name) - start)
        data = f.read(3 * LONGEST_BLOCK)
    for mark in MARKS:
        first = data.find(mark, 0, LONGEST_BLOCK)
        # One mark could be chance, a second one at a block's distance isn't
        if first != -1:
            second = data.find(mark, first + 90, first + LONGEST_BLOCK + 4)
            if second != -1 and data.find(
                    mark, 2 * second - first,
                    2 * second - first + 4) != -1:
                # Whole blocks only: a decoder may stop the program over a
                # piece of one at the end
                block = second - first
                return (start + first, (length - first) // block * block)
    return None


def surround_for(uri):
    """
        Say if a song needs its wrapping taken off
        @param uri as str
        @return (str, int, int)/None => path, start, length
    """
    if not uri or not uri.lower().endswith(".wav"):
        return None
    if uri not in known:
        known[uri] = None
        try:
            name = unquote(urlparse(uri).path)
            found = find_dts(name)
            if found is not None:
                known[uri] = (name,) + found
        except Exception as e:
            Logger.warning("surround_for(): %s: %s", uri, e)
    return known[uri]


def prefer_sturdy_decoder():
    """
        GStreamer's own "dtsdec" ends the whole program when a block isn't
        as long as it thinks. FFmpeg's decoder doesn't, so that one decodes
    """
    registry = Gst.Registry.get()
    sturdy = registry.lookup_feature("avdec_dca")
    fragile = registry.lookup_feature("dtsdec")
    if sturdy is not None and fragile is not None:
        fragile.set_rank(Gst.Rank.NONE)


class Feeder:
    """
        Gives the player the sound of such a file, block after block
    """
    PIECE = 1 << 16

    def __init__(self, source, name, start, length):
        """
            Init feeder
            @param source as Gst.Element => appsrc
            @param name as str
            @param start as int
            @param length as int
        """
        self.__file = open(name, "rb")
        self.__start = start
        self.__length = length
        self.__at = 0
        source.set_property("format", Gst.Format.BYTES)
        source.set_property("stream-type", 1)  # it can jump
        source.set_property("size", length)
        source.set_property("caps", Gst.Caps.from_string("audio/x-dts"))
        source.connect("need-data", self.__on_need_data)
        source.connect("seek-data", self.__on_seek_data)

    def __on_need_data(self, source, wanted):
        self.__file.seek(self.__start + self.__at)
        data = self.__file.read(min(self.PIECE, self.__length - self.__at))
        if not data:
            source.emit("end-of-stream")
            return
        block = Gst.Buffer.new_wrapped(data)
        block.offset = self.__at
        self.__at += len(data)
        source.emit("push-buffer", block)

    def __on_seek_data(self, source, position):
        self.__at = min(position, self.__length)
        return True
