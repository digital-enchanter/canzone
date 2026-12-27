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

from lollypop.define import App
from lollypop.similars_local import LocalSimilars


class Similars():
    """
        Search similar artists
    """
    def __init__(self):
        """
            Init similars
        """
        self.__local_helper = LocalSimilars()

    def get_similar_artists(self, artist_ids, cancellable):
        """
            Get similar artists
            @param artist_ids as [int]
            @param cancellable as Gio.Cancellable
            @return [(str, None)]
        """
        artist_names = []
        result = []
        for artist_id in artist_ids:
            artist_names.append(App().artists.get_name(artist_id))

        if not result:
            result = self.__local_helper.get_similar_artists(
                artist_names, cancellable)
        return result
