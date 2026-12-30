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

import re
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from secrets import token_urlsafe
from socketserver import TCPServer
from threading import Thread, Timer

from lollypop.wall_theme import HOME, NAME, VERSION

"""
    Hands a record that MusicBrainz doesn't know over to its form for new
    ones, filled in. The form opens in the browser, where somebody looks it
    through and sends it: nothing is added from here. What it can be given:
    https://musicbrainz.org/doc/Development/Seeding/Release_Editor
    Nothing here knows the window or the library: it can be tried by itself.
"""

FORM = "https://musicbrainz.org/release/add"
# Their own word for a form that shows everything anyway: without it they ask
# first whether a stranger on 127.0.0.1 may fill it in. Who isn't logged in
# there does that first, and the form is kept meanwhile, up to 64 KB (their
# server's Controller/MetaBrainz.pm, read on 29 Dec 2026)
STRAIGHT = FORM + "?skip_confirmation=1"
# What they write on a record by many
VARIOUS = ("Various Artists", "89ad4ac3-39f7-470e-963a-56509c546377")
NOBODY = ("", "unknown", "various artists", "various", "va")
MINUTES = 5       # so long the browser can fetch the page


class Song:
    """
        One song of a record
    """
    __slots__ = ("disc", "number", "name", "artists", "length")

    def __init__(self, disc, number, name, artists, length):
        """
            Init song
            @param disc as int => 0 if nobody wrote it down
            @param number as int => likewise
            @param name as str
            @param artists as [str]
            @param length as int => ms
        """
        self.disc = disc or 0
        self.number = number or 0
        self.name = tidy(name)
        self.artists = [a for a in map(tidy, artists)
                        if a.lower() not in NOBODY]
        self.length = int(length or 0)


class Record:
    """
        A record as the files here know it
    """

    def __init__(self, name, artists, songs):
        """
            Init record
            @param name as str
            @param artists as [str]
            @param songs as [Song] => in order
        """
        self.name = tidy(name)
        self.songs = songs
        self.artists = [a for a in map(tidy, artists)
                        if a.lower() not in NOBODY]
        if not self.artists and songs and all(
                s.artists == songs[0].artists for s in songs):
            self.artists = songs[0].artists

    @property
    def is_known_enough(self):
        """
            True if it says what a record has to say: its name, whose it is
            and what its songs are called
            @return bool
        """
        return bool(self.name and self.songs and
                    all(s.name for s in self.songs) and
                    (self.artists or all(s.artists for s in self.songs)))

    @property
    def whose(self):
        """
            Whose it is, in words
            @return str
        """
        return together(self.artists) or VARIOUS[0]

    @property
    def discs(self):
        """
            Its songs, disc by disc
            @return [[Song]]
        """
        discs = {}
        for song in self.songs:
            discs.setdefault(max(1, song.disc), []).append(song)
        return [discs[key] for key in sorted(discs)]

    def numbers(self, songs):
        """
            What the songs of a disc are numbered with. Two with one number,
            or one without: then they are simply counted
            @param songs as [Song]
            @return [int]
        """
        numbers = [song.number for song in songs]
        if all(numbers) and len(set(numbers)) == len(numbers):
            return numbers
        return list(range(1, len(songs) + 1))

    def guests(self, song):
        """
            Whose a song is, if not simply the record's
            @param song as Song
            @return [str]
        """
        return [] if set(song.artists) == set(self.artists) else song.artists

    @property
    def is_missing_some(self):
        """
            True if its numbers say that there are songs which aren't here
            @return bool
        """
        before = 0
        for songs in self.discs:
            numbers = {s.number for s in songs if s.number}
            # Some count on where the disc before ended
            start = before + 1 if before + 1 in numbers else 1
            if numbers and max(numbers) - start + 1 > len(songs):
                return True
            before += len(songs)
        discs = {s.disc for s in self.songs if s.disc}
        return bool(discs) and max(discs) > len(discs)

    @property
    def fields(self):
        """
            What the form is given
            @return [(str, str)]
        """
        fields = [("name", self.name)]
        if self.artists:
            fields += credit("", self.artists)
        else:
            fields += [("artist_credit.names.0.name", VARIOUS[0]),
                       ("artist_credit.names.0.mbid", VARIOUS[1])]
        for (x, songs) in enumerate(self.discs):
            for (y, (number, song)) in enumerate(zip(self.numbers(songs),
                                                     songs)):
                start = "mediums.%d.track.%d." % (x, y)
                fields += [(start + "name", song.name),
                           (start + "number", str(number))]
                if song.length > 0:
                    fields.append((start + "length", str(song.length)))
                fields += credit(start, self.guests(song))
        fields.append((
            "edit_note", "Filled in from the tags of my own files by %s %s, "
            "a music player: %s" % (NAME, VERSION, HOME)))
        return fields


def tidy(text):
    """
        A name on one line, without signs nobody sees
        @param text as str
        @return str
    """
    return re.sub(r"[\x00-\x20\x7f\u2028\u2029]+", " ", text or "").strip()


def between(i, artists):
    """
        What stands after one of several names
        @param i as int
        @param artists as [str]
        @return str
    """
    left = len(artists) - 1 - i
    return "" if left == 0 else " & " if left == 1 else ", "


def together(artists):
    """
        Several names in a row
        @param artists as [str]
        @return str
    """
    return "".join(name + between(i, artists)
                   for (i, name) in enumerate(artists))


def credit(start, artists):
    """
        Whose something is
        @param start as str => what the names of the fields begin with
        @param artists as [str]
        @return [(str, str)]
    """
    fields = []
    for (i, name) in enumerate(artists):
        key = "%sartist_credit.names.%d." % (start, i)
        # As it is written on the record, and who is looked for there
        fields += [(key + "name", name), (key + "artist.name", name)]
        if between(i, artists):
            fields.append((key + "join_phrase", between(i, artists)))
    return fields


def page(record):
    """
        A page that goes on to their form by itself, and with a button where
        it can't. Somebody who comes back to it isn't sent off again
        @param record as Record
        @return str
    """
    return PAGE % (escape(record.name), escape(STRAIGHT), "\n".join(
        '<input type="hidden" name="%s" value="%s">' % (
            escape(key), escape(value)) for (key, value) in record.fields))


class Server(ThreadingHTTPServer):
    """
        For this computer alone
    """

    def server_bind(self):
        """
            HTTPServer's own asks the network what this computer is called,
            and that can take a while
        """
        TCPServer.server_bind(self)
        (self.server_name, self.server_port) = self.server_address[:2]


class Handover:
    """
        Shows one page to the browser, under an address nobody can guess, for
        a few minutes
    """

    def __init__(self, text, seconds=MINUTES * 60):
        """
            Init handover
            @param text as str
            @param seconds as float
            @raise OSError
        """
        content = text.encode("utf-8", "replace")
        where = "/" + token_urlsafe(16)

        class Answer(BaseHTTPRequestHandler):
            # Browsers like to open a second line and say nothing on it
            timeout = 20

            def do_GET(self):
                is_right = self.path == where
                self.send_response(200 if is_right else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length",
                                 str(len(content) if is_right else 0))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                if is_right:
                    self.wfile.write(content)

            def log_message(self, *ignore):
                pass

        self.__server = Server(("127.0.0.1", 0), Answer)
        self.address = "http://127.0.0.1:%d%s" % (self.__server.server_port,
                                                  where)
        Thread(target=self.__server.serve_forever, daemon=True).start()
        self.__timer = Timer(seconds, self.close)
        self.__timer.daemon = True
        self.__timer.start()

    def close(self):
        """
            Show it no more. Nobody waits for it
        """
        (server, self.__server) = (self.__server, None)
        if server is None:
            return
        self.__timer.cancel()

        def stop():
            server.shutdown()
            server.server_close()
        Thread(target=stop, daemon=True).start()


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>To MusicBrainz</title>
<style>
body { margin: 0; min-height: 100vh; display: flex; align-items: center;
  justify-content: center; background: #0c0d0f; color: #eef0f3;
  font: 16px/1.55 Ubuntu, system-ui, sans-serif; }
main { max-width: 32em; padding: 2em; }
h1 { font-size: 1.5em; line-height: 1.25; margin: 0 0 0.5em; }
p { color: #a9aeb7; margin: 0 0 1.5em; }
button { font: inherit; color: #111316; background: #eef0f3; border: 0;
  border-radius: 1.4em; padding: 0.6em 1.3em; cursor: pointer; }
button:hover, button:focus-visible { background: #ffffff; }
</style>
</head>
<body>
<main>
<h1>%s</h1>
<p>MusicBrainz opens its form with what your files say about this record.
Nothing is added until you send it there.</p>
<form method="post" action="%s" accept-charset="utf-8">
%s
<button type="submit">Go on to MusicBrainz</button>
</form>
</main>
<script>
var how = performance.getEntriesByType("navigation")[0];
if (!how || how.type !== "back_forward") document.forms[0].submit();
</script>
</body>
</html>
"""
