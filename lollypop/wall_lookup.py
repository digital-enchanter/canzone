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
import re
import socket
from difflib import SequenceMatcher
from http.client import HTTPException, HTTPSConnection
from threading import Lock
from time import monotonic, sleep
from urllib.parse import quote, urljoin, urlsplit

from lollypop.search_index import plain

"""
    Asks MusicBrainz, the free music encyclopaedia, what a song is called, and
    the Cover Art Archive for its cover. Neither needs an account or a key.
    Nothing here knows the window or the library: it can be tried by itself.
"""

MUSICBRAINZ = "https://musicbrainz.org/ws/2/"
COVERS = "https://coverartarchive.org/"
WIKIDATA = "https://www.wikidata.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
PAUSE = 1.1       # MusicBrainz asks for one question a second at most
TRIES = 12        # when its servers are busy
SURE = 0.88       # as alike as names must be to count as the same
# What downloaders and video sites add to a song's name
NOISE = re.compile(
    r"\b(official|video|videoclip|audio|music video|lyrics?|lyric|hd|hq|4k|"
    r"visuali[sz]er|full (song|album|version)|free download|original mix|"
    r"original|remaster(ed)?|\d{4} remaster(ed)?|\d+ ?kbps|youtube\w*|"
    r"mp3\w*|spotidown\w*|spotimate\w*|spotifymate\w*|spotifydown\w*|"
    r"explicit|premiere|out now|ncs release|from the .*)\b", re.I)


class Unanswered(Exception):
    """
        Nobody answered: that is not the same as "not found"
    """


class Found:
    """
        One answer: a song or an album as the encyclopaedia knows it
    """
    __slots__ = ("name", "artists", "album", "year", "number", "cover",
                 "alike", "seconds", "kind")

    def __init__(self, name, artists, album, year, number, cover, alike,
                 seconds, kind):
        """
            Init answer
            @param name as str
            @param artists as [str]
            @param album as str
            @param year as int/None
            @param number as int/None => its place on the album
            @param cover as str => release group, asked for its cover
            @param alike as float => 0 to 1
            @param seconds as int/None
            @param kind as str => "Album", "Single", "EP", "Compilation"
        """
        self.name = name
        self.artists = artists
        self.album = album
        self.year = year
        self.number = number
        self.cover = cover
        self.alike = alike
        self.seconds = seconds
        self.kind = kind

    @property
    def is_sure(self):
        """
            True if nobody needs to look at it twice
            @return bool
        """
        return self.alike >= SURE


class Lookup:
    """
        The questions, one after the other and never faster than allowed,
        whoever asks
    """
    __lock = Lock()
    __last = 0

    def __init__(self, agent):
        """
            Init lookup
            @param agent as str => who asks
        """
        self.__agent = agent
        self.__covers = {}

    def song(self, name, artists, seconds=0, limit=8):
        """
            Look for a song
            @param name as str
            @param artists as str => may be empty: then the name holds both
            @param seconds as float => its length, the best witness there is
            @param limit as int
            @return [Found] => the likeliest first
        """
        return self.songs([(name, artists, seconds)], limit)[0]

    def songs(self, wanted, limit=8):
        """
            Look for a few songs with one question
            @param wanted as [(str, str, float)] => name, artists, seconds
            @param limit as int
            @return [[Found]] => for each song, the likeliest first
        """
        pairs = [guesses(name, artists) for (name, artists, seconds)
                 in wanted]
        words = []
        for (title, artist) in dict.fromkeys(p for ps in pairs for p in ps):
            if title:
                words.append('(recording:"%s"%s)' % (
                    escape(title), ' AND artist:"%s"' % escape(artist)
                    if artist else ""))
        if not words:
            return [[] for w in wanted]
        data = self.__ask("recording?query=%s&limit=%d&fmt=json" % (
            quote(" OR ".join(words)), 25 if len(words) == 1 else 100))
        result = []
        for (i, (name, artists, seconds)) in enumerate(wanted):
            answers = []
            for (title, artist) in pairs[i]:
                for recording in data.get("recordings", []):
                    if likeness(title, recording.get("title", "")) > 0.5:
                        answers += self.__read(recording, title, artist,
                                               seconds)
            result.append(best(answers, limit))
        return result

    def album(self, name, artists, limit=8):
        """
            Look for an album
            @param name as str
            @param artists as str
            @param limit as int
            @return [Found]
        """
        title = clean(name)
        words = 'releasegroup:"%s"' % escape(title)
        if artists:
            words += ' AND artist:"%s"' % escape(first_of(artists))
        data = self.__ask("release-group?query=%s&limit=15&fmt=json" %
                          quote(words))
        answers = []
        for group in data.get("release-groups", []):
            names = credit(group)
            close = min(likeness(title, group.get("title", "")),
                        likeness(first_of(artists), " ".join(names))
                        if artists else 0.8)
            answers.append(Found(
                "", names, group.get("title", ""),
                year_of(group.get("first-release-date")), None, group["id"],
                close, None, group.get("primary-type") or ""))
        return best(answers, limit)

    def photograph(self, name, titles=(), wide=1920):
        """
            A photograph of an artist, from Wikimedia Commons: MusicBrainz
            knows who it is, Wikidata which picture is theirs
            @param name as str
            @param titles as [str] => songs of theirs: several artists have
                   the same name, and a song says which is meant
            @param wide as int => px
            @return (bytes/None, str) => the picture, and who took it
            @raise Unanswered
        """
        person = self.__person(name, titles)
        if person is None:
            return (None, "")
        data = self.__ask("artist/%s?inc=url-rels&fmt=json" % person)
        items = [r["url"]["resource"].rsplit("/", 1)[-1]
                 for r in data.get("relations", [])
                 if r.get("type") == "wikidata"]
        if not items:
            return (None, "")
        claims = self.__get(WIKIDATA + "?action=wbgetclaims&property=P18&"
                            "format=json&entity=" + quote(items[0]))
        try:
            title = claims["claims"]["P18"][0]["mainsnak"]["datavalue"][
                "value"]
        except (KeyError, IndexError, TypeError):
            return (None, "")
        pages = self.__get(
            COMMONS + "?action=query&prop=imageinfo&iiprop=url|extmetadata&"
            "iiurlwidth=%d&format=json&titles=" % wide +
            quote("File:" + title))
        try:
            info = list(pages["query"]["pages"].values())[0]["imageinfo"][0]
        except (KeyError, IndexError, TypeError):
            return (None, "")
        about = info.get("extmetadata", {})

        def say(key):
            text = about.get(key, {}).get("value", "")
            return re.sub(r"\s+", " ", re.sub("<[^>]*>", "", text)).strip()
        credit = ", ".join(part for part in (
            say("Artist")[:60], say("LicenseShortName")) if part)
        (status, picture, wait) = fetch(info.get("thumburl") or info["url"],
                                        self.__agent)
        if status != 200:
            raise Unanswered(status)
        return (picture, "%s, Wikimedia Commons" % credit if credit else
                "Wikimedia Commons")

    def cover_address(self, group, size=500):
        """
            Where the cover of a release lies, None if there is none
            @param group as str
            @param size as int => 250, 500 or 1200
            @return str/None
        """
        return COVERS + "release-group/%s/front-%d" % (group, size)

    def picture(self, group, size=500):
        """
            Get a cover
            @param group as str
            @param size as int
            @return bytes/None
        """
        key = (group, size)
        if key not in self.__covers:
            if len(self.__covers) > 60:
                self.__covers.clear()
            (status, data, wait) = fetch(self.cover_address(group, size),
                                         self.__agent)
            if status not in (200, 404):
                return None
            if data is not None and data[:3] != b"\xff\xd8\xff" and\
                    data[:8] != b"\x89PNG\r\n\x1a\n":
                # Whatever comes with "200" and is neither a JPEG nor a PNG
                # is no cover, and nothing to write into a music file
                data = None
            self.__covers[key] = data
        return self.__covers[key]

#######################
# PRIVATE             #
#######################
    def __get(self, address):
        """
            Get something from Wikimedia
            @param address as str
            @return {}
            @raise Unanswered
        """
        (status, data, wait) = fetch(address, self.__agent)
        if status != 200:
            raise Unanswered(status)
        return json.loads(data.decode("utf-8"))

    def __person(self, name, titles):
        """
            Who is meant
            @param name as str
            @param titles as [str]
            @return str/None => MusicBrainz's number for them
            @raise Unanswered
        """
        for title in titles[:2]:
            data = self.__ask("recording?query=%s&limit=10&fmt=json" % quote(
                'recording:"%s" AND artist:"%s"' % (
                    escape(title), escape(name))))
            who = [c["artist"]["id"]
                   for r in data.get("recordings", [])
                   for c in r.get("artist-credit", [])
                   if isinstance(c, dict) and "artist" in c and max(
                       likeness(name, c["artist"].get("name", "")),
                       likeness(name, c.get("name", ""))) > 0.93]
            if who:
                return max(set(who), key=who.count)
        data = self.__ask("artist?query=%s&limit=5&fmt=json" % quote(
            'artist:"%s"' % escape(name)))
        found = [a["id"] for a in data.get("artists", [])
                 if likeness(name, a.get("name", "")) > 0.93]
        # Several with one name, and no song that says which: better nobody
        # than somebody else
        if not found or titles and len(found) > 1:
            return None
        return found[0]

    def __ask(self, question):
        """
            Ask MusicBrainz, not more often than it allows. When it is
            busy it says so, and how long to wait
            @param question as str
            @return {}
            @raise Unanswered
        """
        with self.__lock:
            for i in range(TRIES):
                wait = self.__last + PAUSE - monotonic()
                if wait > 0:
                    sleep(wait)
                (status, data, wait) = fetch(MUSICBRAINZ + question,
                                             self.__agent)
                Lookup.__last = monotonic()
                if status == 200:
                    return json.loads(data.decode("utf-8"))
                if status not in (429, 503) and i >= 2:
                    break
                sleep(min(10, wait))
        raise Unanswered(status)

    def __read(self, recording, title, artist, seconds):
        """
            What one answer says
            @param recording as {}
            @param title as str => what we asked for
            @param artist as str
            @param seconds as float
            @return [Found]
        """
        names = credit(recording)
        length = (recording.get("length") or 0) / 1000
        close = likeness(title, recording.get("title", ""))
        if artist:
            close = min(close, max([likeness(artist, " ".join(names))] +
                                   [likeness(artist, n) for n in names]))
        else:
            close = min(close, 0.8)
        if seconds and length:
            # The same length is a strong witness, another one a strong
            # doubt: a live take, a radio cut, another song
            apart = abs(seconds - length)
            doubt = -0.06 if apart < 3 else 0 if apart < 8 else\
                0.12 if apart < 25 else 0.25
            # Title and artist to the letter: then it is a cut of that song
            close -= min(doubt, 0.08) if close >= 0.995 else doubt
        elif not length:
            close -= 0.05
        found = []
        for release in recording.get("releases", []):
            group = release.get("release-group", {})
            kinds = group.get("secondary-types") or []
            kind = "Compilation" if "Compilation" in kinds or\
                "DJ-mix" in kinds else group.get("primary-type") or ""
            # One's own album or single, before somebody's collection
            place = {"Album": 0, "Single": 0.004, "EP": 0.006}.get(
                kind, 0.03) + (0.01 if release.get("status") !=
                               "Official" else 0) + 0.02 * len(
                [k for k in kinds if k != "Compilation"])
            media = (release.get("media") or [{}])[0]
            tracks = media.get("track") or [{}]
            number = tracks[0].get("number", "")
            found.append(Found(
                recording.get("title", ""), names,
                release.get("title", ""), year_of(release.get("date")),
                int(number) if str(number).isdigit() else None,
                group.get("id"), min(1, close) - place, length or None, kind))
        if not found:
            found.append(Found(recording.get("title", ""), names, "", None,
                               None, None, min(1, close) - 0.05,
                               length or None, ""))
        return found


def fetch(address, agent, limit=8000000):
    """
        Get something from the web. IPv4 first: where IPv6 is announced but
        broken, waiting for it takes minutes
        @param address as str
        @param agent as str
        @param limit as int => bytes at most
        @return (int, bytes/None, float) => status, 0 if nobody answered;
                what came; seconds to wait before asking again
    """
    for i in range(5):
        parts = urlsplit(address)
        if parts.scheme == "http":
            address = "https" + address[4:]
            parts = urlsplit(address)
        connection = HTTPSConnection(parts.hostname, parts.port, timeout=15)
        connection._create_connection = connect
        try:
            connection.request("GET", parts.path + (
                "?" + parts.query if parts.query else ""),
                headers={"User-Agent": agent, "Accept": "*/*"})
            answer = connection.getresponse()
            if answer.status in (301, 302, 303, 307, 308):
                address = urljoin(address, answer.getheader("Location"))
                continue
            wait = answer.getheader("Retry-After") or "1"
            return (answer.status,
                    answer.read(limit) if answer.status == 200 else None,
                    float(wait) if wait.isdigit() else 1)
        except (OSError, ValueError, HTTPException):
            return (0, None, 1)
        finally:
            connection.close()
    return (0, None, 1)


def connect(address, timeout=None, source_address=None):
    """
        Connect, over IPv4 if there is one
        @return socket
    """
    (host, port) = address
    found = sorted(socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM),
                   key=lambda a: a[0] != socket.AF_INET)
    error = OSError("no address")
    for (family, kind, protocol, name, where) in found[:3]:
        try:
            s = socket.socket(family, kind, protocol)
            s.settimeout(timeout)
            s.connect(where)
            return s
        except OSError as e:
            error = e
    raise error


def clean(name):
    """
        A name without what downloaders and video sites added to it
        @param name as str
        @return str
    """
    name = re.sub(r"\.(mp3|flac|wav|m4a|ogg|opus|mp4)$", "", name, flags=re.I)
    if " " not in name and name.count("-") + name.count("_") > 1:
        # a-name-like-this
        name = re.sub("[-_]+", " ", name)
    name = name.replace("_", " ")

    def bracket(match):
        return "" if NOISE.search(match.group(0)) else match.group(0)
    name = re.sub(r"[\(\[][^\)\]]*[\)\]]", bracket, name)
    name = re.sub(r"\s*[|].*$", "", name)
    name = re.sub(r"\s+(official|lyrics?|hd|hq|4k)\s*(video|audio)?$", "",
                  name, flags=re.I)
    return re.sub(r"\s+", " ", name).strip(" -\u2013")


def first_of(artists):
    """
        The first of several artists
        @param artists as str
        @return str
    """
    return re.split(r"\s*(?:,|;|&| feat\.? | ft\.? | featuring | x )\s*",
                    artists or "", flags=re.I)[0].strip()


def guesses(name, artists):
    """
        What a song may be called, the likeliest first. "Artist - Title" is
        read both ways round: files are named both ways
        @param name as str
        @param artists as str
        @return [(str, str)] => title, artist
    """
    title = clean(name)
    artist = first_of(clean(artists)) if artists and artists not in (
        "Unknown", "Various Artists") else ""
    pairs = []
    if " - " in title:
        (a, b) = [part.strip() for part in title.split(" - ", 1)]
        if artist and likeness(artist, a) > 0.8:
            pairs.append((b, artist))
        elif artist and likeness(artist, b) > 0.8:
            pairs.append((a, artist))
        elif artist:
            pairs.append((title, artist))
        else:
            pairs += [(b, first_of(a)), (a, first_of(b))]
    else:
        pairs.append((title, artist))
    # A featured guest is seldom part of the title
    return [(re.sub(r"\s*[\(\[]?\b(feat|ft|featuring)\b.*$", "", t,
                    flags=re.I).strip() or t, a) for (t, a) in pairs]


def likeness(one, two):
    """
        How alike two names are, whatever their accents and signs
        @param one as str
        @param two as str
        @return float => 0 to 1
    """
    (one, two) = (" ".join(plain(one).split()), " ".join(plain(two).split()))
    if one == two:
        return 1
    if not one or not two:
        return 0
    return SequenceMatcher(None, one, two).ratio()


def best(answers, limit):
    """
        The likeliest answers, each album once
        @param answers as [Found]
        @param limit as int
        @return [Found]
    """
    answers.sort(key=lambda a: (-round(a.alike, 3), a.year or 9999))
    (seen, kept) = (set(), [])
    for answer in answers:
        key = (plain(answer.album or answer.name), plain(
            " ".join(answer.artists)))
        if key not in seen and answer.alike > 0.4:
            seen.add(key)
            kept.append(answer)
    return kept[:limit]


def credit(thing):
    """
        Who made it
        @param thing as {}
        @return [str]
    """
    return [c["name"] for c in thing.get("artist-credit", [])
            if isinstance(c, dict) and c.get("name")]


def year_of(date):
    return int(date[:4]) if date and date[:4].isdigit() else None


def escape(text):
    return re.sub(r'(["\\])', r"\\\1", text)
