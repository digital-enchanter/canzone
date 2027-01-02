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

import gi
gi.require_version("Gst", "1.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GstAudio", "1.0")
gi.require_version("GstPbutils", "1.0")
gi.require_version("TotemPlParser", "1.0")
gi.require_version("Handy", "1")
from gi.repository import Gtk, Gio, GLib, Gdk, Gst, GstPbutils, Handy
Gst.init(None)
GstPbutils.pb_utils_init()

from threading import current_thread
from os import replace
import sys
from pickle import dump
from traceback import print_exc
from signal import signal, SIGINT, SIGTERM

from lollypop.utils import init_proxy_from_gnome
from lollypop.application_actions import ApplicationActions
from lollypop.application_cmdline import ApplicationCmdline
from lollypop.define import LOLLYPOP_DATA_PATH, StorageType
from lollypop.database import Database
from lollypop.player import Player
from lollypop.inhibitor import Inhibitor
from lollypop.artwork import Artwork
from lollypop.artwork_album import AlbumArtwork
from lollypop.artwork_artist import ArtistArtwork
from lollypop.logger import Logger
from lollypop.ws_director import DirectorWebService
from lollypop.sqlcursor import SqlCursor
from lollypop.settings import Settings
from lollypop.database_cache import CacheDatabase
from lollypop.database_albums import AlbumsDatabase
from lollypop.database_artists import ArtistsDatabase
from lollypop.database_genres import GenresDatabase
from lollypop.database_tracks import TracksDatabase
from lollypop.notification import NotificationManager
from lollypop.playlists import Playlists
from lollypop.helper_task import TaskHelper
from lollypop.helper_art import ArtHelper
from lollypop.collection_scanner import CollectionScanner
from lollypop.wall_move import move_settings
from lollypop.wall_single import single
from lollypop.wall_theme import IDENTITY, NAME


class Application(Gtk.Application, ApplicationActions, ApplicationCmdline):
    """
        Lollypop application:
            - Handle appmenu
            - Handle command line
            - Create main window
    """

    def __init__(self, version, data_dir, app_id):
        """
            Create application
            @param version as str
            @param data_dir as str
            @param app_id as str
        """
        Gtk.Application.__init__(
            self,
            application_id=app_id,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        ApplicationCmdline.__init__(self, version)
        self.__app_id = app_id
        self.__data_dir = data_dir
        self.set_property("register-session", True)
        signal(SIGINT, lambda a, b: self.quit())
        signal(SIGTERM, lambda a, b: self.quit())
        # Set main thread name
        # We force it to current python 3.6 name, to be sure in case of
        # change in python
        current_thread().setName("MainThread")
        (self.__proxy_host, self.__proxy_port) = init_proxy_from_gnome()
        GLib.setenv("PULSE_PROP_media.role", "music", True)
        GLib.setenv("PULSE_PROP_application.icon_name",
                    IDENTITY, True)
        # Flatpak hacks
        if GLib.file_test("/app", GLib.FileTest.EXISTS):
            # Set /tmp for GLib, /tmp not accessible in flatpak
            tmp = GLib.environ_getenv(GLib.get_environ(), "XDG_RUNTIME_DIR")
            GLib.setenv("TMPDIR", "%s/app/%s" % (tmp, app_id), True)
        self.cursors = {}
        self.shown_sidebar_tooltip = False
        self.system_supports_color_schemes = False
        self.__window = None
        self.__leaves = False
        settings = Gio.Settings.new("org.gnome.desktop.interface")
        self.animations = settings.get_value("enable-animations").get_boolean()
        GLib.set_application_name(NAME)
        GLib.set_prgname(IDENTITY)
        Gdk.set_program_class(IDENTITY)
        self.connect("activate", self.__on_activate)
        self.connect("shutdown", lambda a: self.__save_state())
        if GLib.environ_getenv(GLib.get_environ(), "DEBUG_LEAK") is not None:
            import gc
            gc.set_debug(gc.DEBUG_LEAK)

    def init(self):
        """
            Init main application
        """
        self.settings = Settings.new()
        try:
            move_settings(self.settings, self.__data_dir)
        except Exception as e:
            Logger.error("Application::init(): %s" % e)
        # Lollypop's own shuffle and repeat: nothing in the window shows them
        for key in ("shuffle", "repeat"):
            self.settings.reset(key)
        # Mount enclosing volume as soon as possible
        uris = self.settings.get_music_uris()
        try:
            for uri in uris:
                if uri.startswith("file:/"):
                    continue
                f = Gio.File.new_for_uri(uri)
                f.mount_enclosing_volume(Gio.MountMountFlags.NONE,
                                         None,
                                         None,
                                         None)
        except Exception as e:
            Logger.error("Application::init(): %s" % e)

        cssProviderFile = Gio.File.new_for_uri(
            "resource:///org/gnome/Lollypop/application.css")
        cssProvider = Gtk.CssProvider()
        cssProvider.load_from_file(cssProviderFile)
        screen = Gdk.Screen.get_default()
        styleContext = Gtk.StyleContext()
        styleContext.add_provider_for_screen(screen, cssProvider,
                                             Gtk.STYLE_PROVIDER_PRIORITY_USER)
        # Devel version, load devel theme
        if self.__app_id is None:
            css = "*:selected{ background-color: red; }"
            cssProvider = Gtk.CssProvider()
            cssProvider.load_from_data(css.encode("utf-8"))
            screen = Gdk.Screen.get_default()
            styleContext = Gtk.StyleContext()
            styleContext.add_provider_for_screen(
                screen, cssProvider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.db = Database()
        self.cache = CacheDatabase()
        self.playlists = Playlists()
        self.albums = AlbumsDatabase(self.db)
        self.artists = ArtistsDatabase(self.db)
        self.genres = GenresDatabase(self.db)
        self.tracks = TracksDatabase(self.db)
        self.player = Player()
        self.inhibitor = Inhibitor()
        self.scanner = CollectionScanner()
        self.notify = NotificationManager()
        self.task_helper = TaskHelper()
        self.art_helper = ArtHelper()
        self.art = Artwork()
        self.art.update_art_size()
        self.album_art = AlbumArtwork()
        self.artist_art = ArtistArtwork()
        self.ws_director = DirectorWebService()
        self.ws_director.start()
        if not self.settings.get_value("disable-mpris"):
            from lollypop.mpris import MPRIS
            MPRIS(self)

        settings = Gtk.Settings.get_default()
        # Fallback setting
        dark = self.settings.get_value("dark-ui")
        if dark:
            settings.set_property(
                "gtk-application-prefer-dark-theme", dark)
        else:
            manager = Handy.StyleManager.get_default()
            if manager.get_system_supports_color_schemes():
                self.system_supports_color_schemes = True
                manager.set_color_scheme(Handy.ColorScheme.PREFER_LIGHT)
        ApplicationActions.__init__(self)

    def do_startup(self):
        """
            Init application
        """
        Gtk.Application.do_startup(self)
        Handy.init()
        if self.__window is None:
            self.init()
            # Started with a file: if it is none of the library's, only
            # that is shown (wall_single), and the window waits until
            # somebody asks for it. Whoever reads the command line knows
            if not [word for word in sys.argv[1:]
                    if not word.startswith("-")]:
                self.show_window(False)

    def show_window(self, present=True):
        """
            Make the window, if there is none yet: with everything that
            belongs to a start, the library read anew and the music where
            it left off
            @param present as bool => bring it to the front if it is there
            @return bool => False: it can't be made, and the program ends
        """
        if self.__window is not None:
            if present:
                self.__window.present()
            return True
        try:
            from lollypop.wall_window import WallWindow
            self.__window = WallWindow()
            self.__window.setup()
        except Exception as e:
            Logger.error("Application::show_window(): %s" % e)
            print_exc()
            self.__say_why(e)
            return False
        # A kill or an empty battery asks nobody: the place in the song
        # is written down every minute
        GLib.timeout_add_seconds(60, self.__save_now_and_then)
        self.__window.connect("delete-event", self.__hide_on_delete)
        self.__window.show()
        self.player.restore_state()
        # A file that plays by itself meanwhile isn't talked over
        single.hold_music()
        return True

    def single_closed(self):
        """
            The file that played by itself is closed. If nothing else is
            there, neither a window nor music, the program ends
        """
        if self.__leaves:
            return
        if self.__window is None:
            GLib.idle_add(self.quit)
        elif not self.__window.get_visible() and not (
                self.settings.get_value("background-mode") and
                self.player.is_playing):
            GLib.idle_add(self.quit, True)

    def quit(self, vacuum=False, wait=100):
        """
            Quit Lollypop
            @param vacuum as bool
            @param wait as int
        """
        self.__leaves = True
        single.close()
        if self.__window is not None:
            self.__window.container.stop()
            self.__window.hide()
        # Force stop after some tries
        if wait < 1000 and not self.ws_director.stop():
            GLib.timeout_add(wait, self.quit, vacuum, wait + 100)
            return
        self.album_art.cancellable.cancel()
        self.artist_art.cancellable.cancel()
        # Then vacuum db
        if vacuum and self.__window is not None:
            self.__vacuum()
        Gio.Application.quit(self)
        if GLib.environ_getenv(GLib.get_environ(), "DEBUG_LEAK") is not None:
            import gc
            gc.collect()
            for x in gc.garbage:
                s = str(x)
                print(type(x), "\n  ", s)

    @property
    def proxy_host(self):
        """
            Get proxy host
            @return str
        """
        return self.__proxy_host

    @property
    def proxy_port(self):
        """
            Get proxy port
            @return int
        """
        return self.__proxy_port

    @property
    def main_window(self):
        """
            Get main window
        """
        return self.__window

    @property
    def window(self):
        """
            Get current application window
            @return Gtk.Window
        """
        return self.__window

    @property
    def data_dir(self):
        """
            Get data dir
            @return str
        """
        return self.__data_dir

#######################
# PRIVATE             #
#######################
    def __say_why(self, error):
        """
            The window can't be made: say so, and end
            @param error as Exception
        """
        dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR,
                                   buttons=Gtk.ButtonsType.CLOSE,
                                   text="%s couldn't start" % NAME)
        dialog.format_secondary_text(str(error))
        dialog.run()
        dialog.destroy()
        Gio.Application.quit(self)

    def __save_now_and_then(self):
        """
            Write the state down while music plays
            @return bool => again
        """
        if self.player.is_playing:
            self.__write_state()
        return True

    def __save_state(self):
        """
            Save player state
        """
        self.__write_state()
        self.player.stop_all()

    def __write_state(self):
        """
            What plays, where it is, and what comes after it
        """
        # Without the window the music was never taken up: what is
        # remembered of it stays as it is
        if not self.settings.get_value("save-state") or\
                self.__window is None:
            return
        track = self.player.current_track
        is_kept = track.id is not None and\
            not track.storage_type & StorageType.EPHEMERAL
        state = [("track_id", track.id if is_kept else None),
                 ("player", [self.player.is_playing, False]),
                 ("queue", self.player.queue),
                 ("position", self.player.position if track.id is not None
                  else 0)]
        if is_kept:
            state.insert(0, ("Albums", self.player.albums))
        for (name, value) in state:
            # Whole or not at all: the old one stays until the new one is
            # written
            place = "%s/%s.bin" % (LOLLYPOP_DATA_PATH, name)
            try:
                with open(place + ".new", "wb") as f:
                    dump(value, f)
                replace(place + ".new", place)
            except Exception as e:
                Logger.error("Application::__write_state(): %s: %s", name, e)

    def __vacuum(self):
        """
            VACUUM DB
        """
        try:
            if self.scanner.is_locked():
                self.scanner.stop()
                GLib.idle_add(self.__vacuum)
                return
            SqlCursor.add(self.db)
            self.tracks.del_non_persistent(False)
            self.tracks.clean(False)
            self.albums.clean(False)
            self.artists.clean(False)
            self.genres.clean(False)
            SqlCursor.remove(self.db)
            self.cache.clean(True)

            for database in (self.db, self.playlists):
                with SqlCursor(database) as sql:
                    # Only when much of it is empty: a large library takes
                    # seconds
                    (empty, whole) = [sql.execute(
                        "PRAGMA main." + what).fetchone()[0]
                        for what in ("freelist_count", "page_count")]
                    if empty * 4 > whole:
                        sql.isolation_level = None
                        sql.execute("VACUUM")
                        sql.isolation_level = ""
        except Exception as e:
            Logger.error("Application::__vacuum(): %s" % e)

    def __hide_on_delete(self, widget, event):
        """
            Hide window
            @param widget as Gtk.Widget
            @param event as Gdk.Event
        """
        # Quit if background mode is on but player is off. Not while a
        # file plays by itself: then its closing decides
        if not single.is_open and (
                not self.settings.get_value("background-mode") or
                not self.player.is_playing):
            GLib.idle_add(self.quit, True)
        return widget.hide_on_delete()

    def __on_activate(self, application):
        """
            Call default handler
            @param application as Gio.Application
        """
        self.show_window()

