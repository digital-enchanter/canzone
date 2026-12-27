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

from lollypop.define import App, Type
from lollypop.utils import get_network_available, emit_signal
from lollypop.logger import Logger
from lollypop.objects_album import Album
from lollypop.artwork_downloader import ArtworkDownloader


class AlbumArtworkDownloader(ArtworkDownloader):
    """
        Download artwork from the web
    """

    def __init__(self):
        """
            Init artwork downloader
        """
        ArtworkDownloader.__init__(self)
        # One asks for covers and sees them first: wall_missing.py
        self.__methods = {}
        self.__queue = []
        self.__downloading = False

    def add_from_uri(self, album, uri, cancellable):
        """
            Add album artwork
            @param album as Album
            @param uri as str
            @param cancellable as Gio.Cancellable
        """
        def on_uri_content(uri, status, data):
            if status:
                self.add(album, data)
                emit_signal(self, "album-artwork-changed", album.id)
        if uri:
            App().task_helper.load_uri_content(uri,
                                               cancellable,
                                               on_uri_content)

    def download(self, album_id):
        """
            Download album artwork
            @param album_id as int
        """
        if not get_network_available("DATA"):
            return
        self.__queue.append(album_id)
        if not self.__downloading:
            App().task_helper.run(self.__download_queue)

    def search(self, artist, album, cancellable):
        """
            Search album artworks
            @param artist as str
            @param album as str
            @param cancellable as Gio.Cancellable
        """
        results = []
        for api in self.__methods.keys():
            if cancellable.is_cancelled():
                return
            uris = self.__methods[api](artist, album, cancellable)
            for uri in uris:
                if cancellable.is_cancelled():
                    return
                results.append((uri, api))
        emit_signal(self, "uri-artwork-found", results)

#######################
# PRIVATE             #
#######################
    def __download_queue(self):
        """
            Cache albums artwork (from queue)
        """
        self.__downloading = True
        try:
            while self.__queue:
                album_id = self.__queue.pop()
                album = App().albums.get_name(album_id)
                artist_ids = App().albums.get_artist_ids(album_id)
                is_compilation = artist_ids and\
                    artist_ids[0] == Type.COMPILATIONS
                if is_compilation:
                    artist = ""
                else:
                    artist = ", ".join(App().albums.get_artists(album_id))
                found = False
                for api in self.__methods.keys():
                    result = self.__methods[api](artist, album)
                    for uri in result:
                        found = True
                        self.add_from_uri(
                            Album(album_id), uri, self.cancellable)
                        break
                    # Found, do not search in another helper
                    if found:
                        break
                # Not found, save empty artwork
                if not found:
                    self.add(Album(album_id), None)
        except Exception as e:
            Logger.error("AlbumArtworkDownloader::__download_queue: %s" % e)
        self.__downloading = False
