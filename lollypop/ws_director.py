# Copyright (c) 2014-2017 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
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

from lollypop.define import App


class DirectorWebService:
    """
        Manage web services
    """

    def __init__(self):
        """
            Init object
        """
        self.__token_ws = None
        self.__collection_ws = None
        self.__lastfm_ws = None
        self.__librefm_ws = None
        self.__listenbrainz_ws = None
        self.__spotify_timeout_id = None
        App().settings.connect("changed::network-access",
                               self.__on_network_access_acl_changed)
        App().settings.connect("changed::network-access-acl",
                               self.__on_network_access_acl_changed)

    def start(self):
        """
            Lollypop's web services started here
        """
        # None: what somebody listens to is told to nobody, also not to
        # ListenBrainz for those who had Lollypop do it

    def stop(self):
        """
            Stop all web services
            @return bool
        """
        stopped = stopping = 0
        if self.__lastfm_ws is not None:
            stopping += 1
            stopped += self.__lastfm_ws.stop()
        if self.__librefm_ws is not None:
            stopping += 1
            stopped += self.__librefm_ws.stop()
        if self.__listenbrainz_ws is not None:
            stopping += 1
            stopped += self.__listenbrainz_ws.stop()
        if self.__collection_ws is not None:
            stopping += 1
            stopped += self.__collection_ws.stop()
        return stopped == stopping

    @property
    def scrobblers(self):
        """
            Get all scrobbling services
            @return [LastFMWebService/ListenBrainzWebService]
        """
        web_services = []
        for ws in [self.__lastfm_ws, self.__librefm_ws,
                   self.__listenbrainz_ws]:
            if ws is not None:
                web_services.append(ws)
        return web_services

    @property
    def lastfm_ws(self):
        """
            Get Last.fm web service
            @return TokenWebService
        """
        return self.__lastfm_ws

    @property
    def token_ws(self):
        """
            Get token web service
            @return TokenWebService
        """
        return self.__token_ws

    @property
    def collection_ws(self):
        """
            Get Collection web service
            @return CollectionWebService
        """
        return self.__collection_ws

#######################
# PRIVATE             #
#######################
    def __on_network_access_acl_changed(self, *ignore):
        """
            Update available webservices
        """
        self.start()
