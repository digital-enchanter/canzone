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

from gi.repository import Gio, GLib

from lollypop.logger import Logger

# The look everybody had who used Canzone before 2 Jan 2027, key by key, as
# GLib writes values. WHOEVER CHANGES A DEFAULT that one sees, or adds a key
# whose default shows another window than before: the default of the
# settings' list is for newcomers. Here stands what the others had, and this
# stays as it is (for a new key: what looks as before it came). Between 1.1
# and 1.4 five defaults gave people another window at an update, who had not
# asked for one. dev/tests/test_look.py knows every key
KNOWN = {
    "cover-pitch": "192",
    "one-size": "true",
    "tool-folded": "false",
    "wall-shape": "'sphere'",
    "wall-shelves": "false",
    "wall-ground": "'black'",
    "wall-missing": "'desktop'",
    "wall-letters": "'divider'",
    "wall-letters-square": "false",
    "line-side": "'right'",
    "line-centred": "true",
    "stage-ground": "'cover'",
    "song-strip": "true",
    "icon-alone": "false",
    "background-mode": "false",
}


def keep_look(settings, used_before):
    """
        Write the look down for whoever has none written down: each key in
        KNOWN that nobody chose gets a value of its own. From then on it is
        this person's, whatever a later version takes for its default
        @param settings as Gio.Settings
        @param used_before as bool => a library is there: the look is the
               one everybody had. Otherwise a newcomer's, the defaults of now
        @return int => how many were written
    """
    schema = settings.get_property("settings-schema")
    count = 0
    for (key, known) in KNOWN.items():
        try:
            if not schema.has_key(key) or\
                    settings.get_user_value(key) is not None:
                continue
            value = settings.get_default_value(key)
            if used_before:
                value = GLib.Variant.parse(value.get_type(), known, None,
                                           None)
            # A value that is the default is written all the same
            if settings.set_value(key, value):
                count += 1
        except Exception as e:
            Logger.error("keep_look(): %s: %s", key, e)
    return count


class Settings(Gio.Settings):
    """
        Lollypop settings
    """

    def __init__(self):
        """
            Init settings
        """
        Gio.Settings.__init__(self)

    def new():
        """
            Return a new Settings object
        """
        settings = Gio.Settings.new("org.digitalenchanter.Canzone")
        settings.__class__ = Settings
        return settings

    def get_music_uris(self):
        """
            Return music uris
            @return [str]
        """
        uris = self.get_value("music-uris")
        if not uris:
            filename = GLib.get_user_special_dir(
                GLib.UserDirectory.DIRECTORY_MUSIC)
            # Not every desktop says where music lies
            home = GLib.get_home_dir() + "/Music"
            if not filename and GLib.file_test(home,
                                               GLib.FileTest.IS_DIR):
                filename = home
            if filename:
                uris = [GLib.filename_to_uri(filename)]
            else:
                Logger.info("You need to add a music uri"
                            " to org.digitalenchanter.Canzone in dconf")
        return list(uris)
