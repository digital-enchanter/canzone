# Canzone: tags that GStreamer doesn't read
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
"""
    What a tagger wrote into a WAV file GStreamer doesn't see at all, and of
    several artists in an M4A or WMA file it gives one. mutagen reads them
"""

from gi.repository import Gio

from lollypop.logger import Logger

BETTER = ("wav", "m4a", "m4b", "m4p", "mp4", "wma", "asf")
APPLE = "----:com.apple.iTunes:"
# What we ask for: how it is called in ID3, MP4, ASF (WMA) and everywhere
# else (Vorbis comments, APE; small letters)
WORDS = {
    "title": (("TIT2",), ("\xa9nam",), ("Title",), ("title",)),
    "artists": (("TPE1",), ("\xa9ART",), ("Author",), ("artist",)),
    "album": (("TALB",), ("\xa9alb",), ("WM/AlbumTitle",), ("album",)),
    "album_artists": (("TPE2",), ("aART",), ("WM/AlbumArtist",),
                      ("albumartist", "album artist")),
    "genres": (("TCON",), ("\xa9gen",), ("WM/Genre",), ("genre",)),
    "number": (("TRCK",), ("trkn",), ("WM/TrackNumber",),
               ("tracknumber", "track")),
    "disc": (("TPOS",), ("disk",), ("WM/PartOfSet",), ("discnumber",
                                                       "disc")),
    "disc_name": (("TSST",), (APPLE + "DISCSUBTITLE",), ("WM/SetSubTitle",),
                  ("discsubtitle", "setsubtitle")),
    "date": (("TDRC", "TYER"), ("\xa9day",), ("WM/Year",), ("date", "year")),
    "original_date": (("TDOR", "TORY"), (
        APPLE + "ORIGINALDATE", APPLE + "originaldate",
        APPLE + "ORIGINALYEAR", APPLE + "originalyear"), (
        "WM/OriginalReleaseTime", "WM/OriginalReleaseYear"),
        ("originaldate", "originalyear")),
    "compilation": (("TCMP",), ("cpil",), ("WM/IsCompilation",),
                    ("compilation",)),
    "artists_sorted": (("TSOP",), ("soar",), ("WM/ArtistSortOrder",),
                       ("artistsort",)),
    "album_artists_sorted": (("TSO2",), ("soaa",),
                             ("WM/AlbumArtistSortOrder",),
                             ("albumartistsort",)),
    "mb_album_id": (("TXXX:MusicBrainz Album Id",),
                    (APPLE + "MusicBrainz Album Id",),
                    ("MusicBrainz/Album Id",), ("musicbrainz_albumid",)),
    "mb_track_id": (("UFID:http://musicbrainz.org",),
                    (APPLE + "MusicBrainz Track Id",),
                    ("MusicBrainz/Track Id",), ("musicbrainz_trackid",)),
    "mb_artist_id": (("TXXX:MusicBrainz Artist Id",),
                     (APPLE + "MusicBrainz Artist Id",),
                     ("MusicBrainz/Artist Id",), ("musicbrainz_artistid",)),
    "mb_album_artist_id": (("TXXX:MusicBrainz Album Artist Id",),
                           (APPLE + "MusicBrainz Album Artist Id",),
                           ("MusicBrainz/Album Artist Id",),
                           ("musicbrainz_albumartistid",)),
}


def is_better(uri):
    """
        Is mutagen the better reader for this kind of file?
        @param uri as str
        @return bool
    """
    return uri.lower().rsplit(".", 1)[-1] in BETTER


def texts(value):
    """
        What stands there, as a list of texts without the empty ones
        @param value as any of mutagen's values
        @return [str]
    """
    if hasattr(value, "genres"):
        value = value.genres
    elif hasattr(value, "text"):
        value = value.text
    elif hasattr(value, "data") and isinstance(value.data, bytes):
        value = [value.data]
    if isinstance(value, (str, bytes, bool, int, tuple)):
        value = [value]
    found = []
    for one in value:
        if isinstance(one, bool):
            one = "1" if one else "0"
        elif isinstance(one, tuple):
            # MP4: number and of how many
            one = str(one[0] or "")
        elif isinstance(one, bytes):
            one = one.decode("utf-8", "replace")
        one = str(getattr(one, "value", one)).strip("\x00 ")
        if one and one not in found:
            found.append(one)
    return found


def read(uri):
    """
        Read a file's tags
        @param uri as str
        @return {str: [str]} => see WORDS; only what is there
    """
    place = Gio.File.new_for_uri(uri).get_path()
    if place is None:
        return {}
    try:
        from mutagen import File
        from mutagen.asf import ASFTags
        from mutagen.id3 import ID3
        from mutagen.mp4 import MP4Tags
        tags = getattr(File(place), "tags", None)
        if tags is None:
            return {}
        kind = 0 if isinstance(tags, ID3) else 1 if isinstance(
            tags, MP4Tags) else 2 if isinstance(tags, ASFTags) else 3
        there = {key.lower(): key for key in tags.keys()} if kind == 3 else {
            key: key for key in tags.keys()}
        found = {}
        for (what, names) in WORDS.items():
            for name in names[kind]:
                values = texts(tags[there[name]]) if name in there else []
                if values:
                    found[what] = values
                    break
        return found
    except Exception as e:
        Logger.warning("wall_tags::read(): %s: %s", uri, e)
    return {}
