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

from lollypop.define import App, StorageType
from lollypop.utils import get_network_available, emit_signal
from lollypop.logger import Logger
from lollypop.artwork_downloader import ArtworkDownloader
from lollypop.wall_lookup import Lookup, Unanswered
from lollypop.wall_names import put_credit
from lollypop.wall_theme import AGENT


class ArtistArtworkDownloader(ArtworkDownloader):
    """
        Download artwork from the web
    """

    def __init__(self):
        """
            Init artwork downloader
        """
        ArtworkDownloader.__init__(self)
        self.__queue = []
        self.__lookup = Lookup(AGENT)
        self.__downloading = False

    def add_from_uri(self, artist, uri, cancellable, storage_type):
        """
            Add artist artwork from URI
            @param artist as str
            @param uri as str
            @param cancellable as Gio.Cancellable
            @param storage_type as int
        """
        def on_uri_content(uri, status, data):
            if status:
                self.add(artist, data, storage_type)
                emit_signal(self, "artist-artwork-changed", artist)
        if uri:
            App().task_helper.load_uri_content(uri,
                                               cancellable,
                                               on_uri_content)

    def download(self, artist, asked=False):
        """
            Fetch an artist's photograph
            @param artist as str
            @param asked as bool => somebody wants to see photographs. By
                   itself it would tell MusicBrainz about every artist here
        """
        if not asked or not get_network_available():
            return
        self.__queue.append(artist)
        if not self.__downloading:
            App().task_helper.run(self.__download_queue)

    def search(self, artist, cancellable):
        """
            Search artist artwork
            @param album as str
            @param cancellable as Gio.Cancellable
        """
        emit_signal(self, "uri-artwork-found", [])

#######################
# PRIVATE             #
#######################
    def __download_queue(self):
        """
            Look for photographs at Wikimedia Commons, where they are free to
            use; whoever took one is named with it
        """
        self.__downloading = True
        try:
            while self.__queue:
                if not get_network_available():
                    # Switched off meanwhile
                    self.__queue = []
                    break
                artist = self.__queue.pop()
                try:
                    (data, credit) = self.__lookup.photograph(artist)
                except Unanswered:
                    continue
                if credit:
                    put_credit(artist, credit)
                # Nothing found: an empty file, so that it isn't asked again
                self.add(artist, data, StorageType.COLLECTION)
        except Exception as e:
            Logger.error("ArtistArtworkDownloader::__download_queue(): %s" % e)
        self.__downloading = False
