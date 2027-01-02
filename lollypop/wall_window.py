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

from gi.repository import Gdk, Gio, GLib, Gtk, Handy, Pango

from os.path import exists
from random import shuffle
from threading import Thread
from time import time

from lollypop.define import App, CACHE_PATH, ScanType, Type
from lollypop.logger import Logger
from lollypop.objects_album import Album
from lollypop.objects_track import Track
from lollypop.progressbar import ProgressBar
from lollypop.search_index import plain
from lollypop.sqlcursor import SqlCursor
from lollypop.wall_canvas import WallCanvas, make_list
from lollypop.wall_covers import Covers
from lollypop.wall_library import Library, Tile
from lollypop.wall_line import Line
from lollypop.wall_link import Link
from lollypop.wall_columns import Columns
from lollypop.wall_missing import MissingPage, Search
from lollypop.wall_past import Past
from lollypop.wall_settings import SettingsPage
from lollypop.wall_songs import SongsPage
from lollypop.wall_stage import Stage
from lollypop.wall_strip import Strip
from lollypop.wall_shapes import NAMES
from lollypop.wall_space import Corner, Space
from lollypop.wall_lookup import fetch
from lollypop.wall_news import is_due, is_newer, newest
from lollypop.wall_accent import accent
from lollypop.wall_theme import (
    AGENT, CSS, HOME, IDENTITY, NAME, VERSION, IconButton, colours, icon)
from lollypop.wall_widget import Desk
from lollypop import wall_order
from lollypop.wall_together import Together
from lollypop.wall_gallery import FEW, Gallery, Offer, pictures_offer
from lollypop.settings import keep_look
from lollypop.wall_ground import Ground, lightest
from lollypop.wall_kde import Shadow

PLACES = [("recent", "recent", "Everything"),
          ("favourites", "star", "Favourites"),
          ("popular", "popular", "Popular"),
          ("albums", "albums", "Albums"),
          ("artists", "artists", "Artists"),
          ("songs", "songs", "Songs"),
          ("playlists", "playlists", "Playlists")]
EMPTY = {
    "favourites": "Nothing here yet. Point at a cover and click its star, "
                  "or press Ctrl+S while a song plays.",
    "popular": "Nothing here yet. What you play most will hang here.",
    "playlists": "You have no playlists yet. Right-click a cover or a song "
                 "to start one."}
# While the first reading goes on: covers, or on the page of songs, songs
READING = "Reading your music\u2026 The first %s here in a moment."
BEHIND = 20       # covers before the clicked one that stay in the queue
AHEAD = 300


# How the keys look around in the wall's other shapes: right, down
MOVES = {Gdk.KEY_Down: (0, 0.4), Gdk.KEY_Up: (0, -0.4),
         Gdk.KEY_Page_Down: (0.8, 0), Gdk.KEY_Page_Up: (-0.8, 0),
         Gdk.KEY_Home: (-1000, 0), Gdk.KEY_End: (1000, 0)}


class Nowhere:
    """
        Stands for parts of the old window the engine still asks for
    """

    def __init__(self, **values):
        self.__dict__.update(values)

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class Bar(Gtk.Box):
    """
        Holds the title bar. That one asks for room for all it has, and no
        window can be narrower than its title bar: half of an ordinary
        screen would be too little. So this one asks for less, and where the
        room is short some buttons step aside, one after the other
    """

    def __init__(self, inside):
        """
            Init bar
            @param inside as Gtk.Widget => the title bar itself
        """
        Gtk.Box.__init__(self)
        self.__inside = inside
        self.__leaving = {}
        inside.set_hexpand(True)
        self.add(inside)

    def set_leaving(self, buttons):
        """
            Say who may step aside
            @param buttons as [Gtk.Widget] => who goes first stands first
        """
        self.__leaving = {button: 0 for button in buttons}
        self.queue_resize()

    def do_get_preferred_width(self):
        """
            What it needs without them, and what it would like with them
            @return (int, int)
        """
        (least, natural) = self.__inside.get_preferred_width()
        for (button, wide) in self.__leaving.items():
            if button.get_visible():
                # One that is hidden says it needs nothing: so remember
                self.__leaving[button] = button.get_preferred_width()[0]
                least -= self.__leaving[button]
            else:
                natural += wide
        return (least, max(least, natural))

    def do_size_allocate(self, allocation):
        """
            Send away as many as have no room, or call them back
            @param allocation as Gdk.Rectangle
        """
        room = allocation.width - self.do_get_preferred_width()[0]
        for (button, wide) in reversed(self.__leaving.items()):
            room -= wide
            if button.get_visible() != (room >= 0):
                button.set_visible(room >= 0)
        Gtk.Box.do_size_allocate(self, allocation)


class WallWindow(Handy.ApplicationWindow):
    """
        The window: icons and search, the line, and the wall
    """

    def __init__(self):
        """
            Init window
        """
        Handy.ApplicationWindow.__init__(
            self, application=App(), title=NAME, icon_name=IDENTITY)
        # Before anything asks how it looks: whoever has music here has used
        # it before, and keeps the window they know
        keep_look(App().settings, not App().tracks.is_empty())
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 10)
        # The colours that change while it runs have a sheet of their own,
        # written anew whenever the desktop's colour or the choice is another
        self.__colours = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.__colours,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 11)

        def on_choice(settings, *ignore):
            accent.choose(settings.get_value("wall-missing").get_string() ==
                          "desktop")
        on_choice(App().settings)
        App().settings.connect("changed::wall-missing", on_choice)
        accent.connect("changed", self.__on_accent)
        self.__on_accent()
        accent.start(self, App().get_dbus_connection())
        self.get_style_context().add_class("wall")
        self.set_size_request(760, 420)
        self.__page = None
        self.__trail = []
        self.__rows = []
        self.__whole = ("", [])
        self.__order = None
        self.__is_full = False
        self.__by_keys = False
        self.__save_id = None
        # Closed, while the music goes on: whether it filled the screen
        self.__gone = None
        self.__update_id = None
        self.__stale = []
        self.__said = None
        self.connect("realize", self.__on_realize)
        self.connect("configure-event", self.__on_configure)
        self.connect("window-state-event", self.__on_window_state)
        self.connect("hide", self.__on_hide)
        self.connect("map-event", self.__on_there)
        self.connect("key-press-event", self.__on_key_press)
        self.connect("button-release-event", self.__on_button_release)
        # On KDE the shadow of the windows around it
        self.__shadow = Shadow(self)

    def setup(self):
        """
            Setup window content
        """
        # The message that is shown, or was
        self.offer = None
        self.library = Library()
        self.covers = Covers()
        self.past = Past()
        self.line = Line(self.covers, self.library, self.past)
        self.canvas = WallCanvas(self.covers, self.library)
        self.canvas.set_pitch(App().settings.get_value("cover-pitch")
                              .get_int32())
        self.songs = SongsPage(self.library)
        self.link = Link(self.library)
        self.together = Together(self.library)
        self.gallery = Gallery(self.library, self.together)
        self.settings = SettingsPage(self.library, self.covers, self.link,
                                     self.together, self.gallery)
        self.missing = MissingPage(self.library, self.covers,
                                   Search(self.library))
        self.progress = ProgressBar()
        box = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
        box.add(self.__make_header())
        box.add(self.progress)
        self.__stack = Gtk.Stack()
        self.__stack.set_transition_type(Gtk.StackTransitionType.NONE)
        wall = Gtk.Overlay()
        wall.add(self.canvas)
        bar = Gtk.Scrollbar.new(Gtk.Orientation.VERTICAL,
                                self.canvas.adjustment)
        bar.set_halign(Gtk.Align.END)
        # Where everything can be seen there is nothing to scroll
        self.canvas.adjustment.connect("changed", lambda a: bar.set_opacity(
            1 if a.get_upper() > a.get_page_size() + 1 else 0))
        wall.add_overlay(bar)
        self.space = Space(self.covers, self.canvas)
        self.corner = Corner(self.space, self.canvas)
        wall.add_overlay(self.space)
        wall.add_overlay(self.corner)
        wall.add_overlay(self.corner.handle)
        self.corner.connect("wanted", self.__on_wanted)
        self.__wall = wall
        self.__stack.add_named(wall, "wall")
        self.__stack.add_named(self.songs, "songs")
        self.__stack.add_named(self.settings, "settings")
        self.__stack.add_named(self.missing, "missing")
        self.columns = Columns(self.covers, self.__tiles_to_hang)
        self.__stack.add_named(self.columns, "equalizer")
        self.settings.connect("changed", self.__on_setting)
        self.link.connect("renewed", self.__on_lists_renewed)
        self.together.connect("renewed", self.__on_lists_renewed)
        self.together.connect("played", self.__on_played_elsewhere)
        self.library.on_star = self.together.soon
        for signal in ("playlists-added", "playlists-removed",
                       "playlists-updated", "playlists-renamed",
                       "playlist-track-added", "playlist-track-removed"):
            App().playlists.connect(signal, lambda *x: self.together.soon())
        App().connect("shutdown", lambda x: (self.gallery.stop(),
                                             self.together.stop()))
        GLib.timeout_add(4000, self.together.start)
        GLib.timeout_add(9000, self.gallery.start)
        GLib.timeout_add(14000, self.offer_pictures)
        GLib.timeout_add(20000, lambda: self.ask_for_news() and False)
        GLib.timeout_add_seconds(3600, self.ask_for_news)

        def on_tell(settings, key):
            # Whoever switches it on wants to know now
            settings.set_value("news-asked", GLib.Variant("x", 0))
            self.ask_for_news()
        App().settings.connect("changed::tell-news", on_tell)
        self.gallery.connect("covers", self.__on_covers_given)
        self.missing.connect("renewed", self.__on_names_renewed)
        self.missing.connect("internet",
                             lambda x: self.show_settings("internet"))
        self.missing.connect("back", lambda x: self.go_back()
                             if self.__trail else self.show_page("recent"))
        self.__overlay = Gtk.Overlay()
        self.__overlay.add(self.__stack)
        self.__overlay.set_vexpand(True)
        # The way out of every page that isn't one of the seven above
        self.__back = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 0)
        self.__back.get_style_context().add_class("back")
        button = Gtk.Button()
        button.get_style_context().add_class("pill")
        button.set_tooltip_text("Back (Escape)")
        button.set_focus_on_click(False)
        inside = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 8)
        arrow = Gtk.Image()

        def draw(*ignore):
            # Anew on a screen of another fineness, like every other icon
            arrow.set_from_surface(icon("backward", 18, "#eef0f3",
                                        arrow.get_scale_factor()))
        arrow.connect("notify::scale-factor", draw)
        draw()
        inside.add(arrow)
        inside.add(Gtk.Label(label="Back"))
        button.add(inside)
        button.connect("clicked", lambda x: self.go_back() if self.__trail
                       else self.show_page("recent"))
        self.__back.add(button)
        self.__back.set_halign(Gtk.Align.START)
        self.__back.set_valign(Gtk.Align.START)
        self.__back.set_margin_start(20)
        self.__back.set_margin_top(20)
        self.__overlay.add_overlay(self.__back)
        # An empty wall: one word in its middle, and the one thing to do
        self.__nothing = Gtk.Box.new(Gtk.Orientation.VERTICAL, 18)
        self.__nothing.get_style_context().add_class("nothing")
        label = Gtk.Label(label="No music yet.")
        label.get_style_context().add_class("empty")
        self.__nothing.add(label)
        self.__choose = Gtk.Button(label="Choose your music folder")
        self.__choose.get_style_context().add_class("pill")
        self.__choose.get_style_context().add_class("first")
        self.__choose.set_halign(Gtk.Align.CENTER)
        self.__choose.set_focus_on_click(False)
        self.__choose.get_accessible().set_description(label.get_text())
        self.__choose.connect("clicked", self.__on_choose)
        self.__nothing.add(self.__choose)
        self.__nothing.set_halign(Gtk.Align.CENTER)
        self.__nothing.set_valign(Gtk.Align.CENTER)
        self.__nothing.show_all()
        self.__nothing.set_no_show_all(True)
        self.__nothing.hide()
        self.__overlay.add_overlay(self.__nothing)
        # The line lies across the top, or stands beside the page
        beside = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 0)
        self.__overlay.set_hexpand(True)
        beside.add(self.__overlay)
        box.add(beside)

        def on_side(*ignore):
            old = self.line.get_parent()
            if old is not None:
                old.remove(self.line)
            if self.line.turn():
                beside.pack_end(self.line, False, False, 0)
            else:
                box.pack_start(self.line, False, False, 0)
                box.reorder_child(self.line, 1)
            self.line.show()
            # Beside an upright line the tool lies along the bottom
            self.corner.lie(self.line.is_upright)
            self.__place_offer()
        on_side()
        App().settings.connect("changed::line-side", on_side)
        self.__over = Gtk.Overlay()
        self.__over.add(box)
        self.ground = Ground(self.__over, self.covers)
        self.ground.on_color = self.__on_ground_color
        self.ground.choose(App().settings.get_value("wall-ground")
                           .get_string())
        self.__stand()
        self.stage = Stage(
            self.library,
            lambda: self.__overlay.translate_coordinates(box, 0, 0)[1],
            lambda: self.line.get_allocated_width()
            if self.line.is_upright else 0)
        self.stage.connect("changed", self.__on_stage_changed)
        self.stage.connect("fullscreen", lambda x: self.__fill_screen())
        self.__over.add_overlay(self.stage)
        self.__over.add_overlay(self.finds)
        self.__over.connect("get-child-position", self.__on_place)
        self.add(self.__over)
        # What the window's smallest size leaves inside its own edge. A
        # wider shadow around it, as KDE's, takes nothing from that
        self.__over.set_size_request(708, 365)
        self.__over.show_all()
        # The stage hides the bars; any movement of the mouse brings them back
        self.__moves = Gtk.EventControllerMotion.new(self)
        self.__moves.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.__moves.connect("motion", self.__on_moved)
        self.__moved_to = None
        # A press beside the search's list puts it away, wherever it lands
        self.__presses = Gtk.GestureMultiPress.new(self)
        self.__presses.set_button(0)
        self.__presses.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.__presses.connect("pressed", self.__on_pressed_anywhere)
        self.progress.hide()
        for (signal, method) in (
                ("play", self.__on_play), ("play-row", self.__on_play_row),
                ("pause", lambda x: App().player.play_pause()),
                ("star", self.__on_star), ("star-row", self.__on_star_row),
                ("artist", lambda x, name: self.show_artist(name)),
                ("menu", self.__on_menu), ("mark", self.__on_mark),
                ("all-songs", lambda x: self.__show_all_songs()),
                ("pointed", lambda x, i: self.line.light(i))):
            self.canvas.connect(signal, method)
            if signal in ("play", "pause", "artist", "menu", "mark"):
                self.space.connect(signal, method)
        self.line.connect("pointed", lambda x, i: self.canvas.light(i))
        self.line.connect("again", lambda x, i: self.play_again(i))
        self.line.connect("menu", lambda x, row: self.__on_menu(x, None, row))
        self.songs.connect("play", self.__on_play_row)
        self.songs.connect("star", self.__on_star_row)
        self.songs.connect("menu", self.__on_menu)
        player = App().player
        player.go_before = self.play_again
        player.connect("current-changed", self.__on_current_changed)
        player.connect("status-changed", self.__on_status_changed)
        player.connect("volume-changed", self.__on_volume_changed)
        App().scanner.connect("scan-finished", self.__on_scan_finished)
        App().scanner.connect("updated", self.__on_library_updated)
        self.__container = Nowhere(
            progress=self.progress, show_view=self.__show_view,
            add_overlay=self.__add_overlay, go_back=self.go_back,
            go_home=lambda: self.show_page("recent"),
            reload_view=self.reload, show_filter=self.__focus_search,
            stack=Nowhere(),
            widget=Nowhere(get_folded=lambda: False),
            can_go_back=False)
        self.__toolbar = Nowhere(
            end=Nowhere(devices_popover=Nowhere(devices=[])),
            playback=Nowhere(back_button=Nowhere(
                get_sensitive=lambda: bool(self.__trail))))
        self.__stack.connect("notify::visible-child-name",
                             self.__on_page_shown)
        self.show_page("recent")
        self.canvas.grab_focus()
        self.__update_player()
        self.__first = self.canvas.connect_after(
            "size-allocate", self.__on_first_size)
        self.desk = Desk(self)
        self.strip = Strip(self.covers)
        self.connect("notify::is-active", lambda *x: self.strip.leave()
                     if self.is_active() else None)
        self.library.take_in_stars()
        wrong = self.library.misnamed()
        if wrong:
            # Names put right earlier than the library knew of such things
            GLib.timeout_add(4000, lambda: self.library.renew(wrong))

    def show_page(self, name):
        """
            Show one of the places
            @param name as str
        """
        self.__trail = []
        self.__entry.set_text("")
        self.__go(("page", name))

    def show_artist(self, name):
        """
            Show an artist's songs and albums
            @param name as str
        """
        self.__go(("artist", name))

    def show_found(self, typed):
        """
            Show everything a search finds
            @param typed as str
        """
        self.__go(("found", typed))

    def go_back(self, *ignore):
        """
            Go to the page before this one
        """
        if self.__trail:
            page = self.__trail.pop()
            self.__page = None
            self.__go(page, False)

    def reload(self, *ignore):
        """
            Read this page again, and stay where we are on it
        """
        value = self.canvas.adjustment.get_value()
        shifts = self.canvas.shifts
        page = self.__page
        if page is not None and page[0] not in ("settings", "missing",
                                                "lookup"):
            self.__page = None
            self.__go(page, False, True)
            self.canvas.shifts = shifts
            self.canvas.adjustment.set_value(value)

    @property
    def container(self):
        """
            What the engine asks for in the old window
            @return Nowhere
        """
        return self.__container

    @property
    def toolbar(self):
        """
            What the engine asks for in the old window
            @return Nowhere
        """
        return self.__toolbar

    @property
    def miniplayer(self):
        """
            There is none here
            @return None
        """
        return None

    @property
    def folded(self):
        """
            The old window folded on phones, this one doesn't
            @return bool
        """
        return False

    @property
    def page(self):
        """
            The page shown
            @return (str, str)
        """
        return self.__page

    @property
    def search_entry(self):
        """
            Where one types
            @return Gtk.Entry
        """
        return self.__entry

    def do_show(self):
        """
            Show it. One that was closed comes back as it was
        """
        fills = self.__gone
        if fills is not None:
            self.__say_place()
            if fills:
                # Before it fills the screen again, or the window manager
                # doesn't know what it goes back to
                self.__lay()
                self.maximize()
        Handy.ApplicationWindow.do_show(self)
        if fills:
            # Or GTK may keep the size asked for in its pocket, and send it
            # when the window fills the screen already
            self.check_resize()

#######################
# PRIVATE: THE PARTS  #
#######################
    def __make_header(self):
        """
            Icons, search, and the buttons. What plays stands on the line
            @return Gtk.Widget
        """
        header = self.__header = Handy.HeaderBar()
        header.set_show_close_button(True)
        self.__roll = IconButton("down", "Only the artwork (Ctrl+Down)", 24)
        self.__roll.connect("clicked", lambda x: self.stage.toggle())
        header.set_custom_title(self.__roll)
        places = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 0)
        self.__places = {}
        for (name, icon, tip) in PLACES:
            button = IconButton(icon, tip, 22, True)
            button.connect("clicked", lambda x, n: self.show_page(n), name)
            places.add(button)
            self.__places[name] = button
        header.pack_start(places)
        self.__entry = Gtk.SearchEntry()
        self.__entry.get_style_context().add_class("find")
        self.__entry.set_placeholder_text("Search songs, artists and albums")
        # With all five buttons it just fits half of a screen of 1920
        self.__entry.set_width_chars(8)
        self.__entry.set_max_width_chars(44)
        self.__entry.set_valign(Gtk.Align.CENTER)
        self.__entry.set_margin_start(14)
        header.pack_start(self.__entry)
        from lollypop.wall_finds import Finds
        self.finds = Finds(self.__entry, self.library, self.covers)
        self.finds.connect("artist", lambda x, name: self.show_artist(name))
        self.finds.connect("album", self.__on_found_album)
        self.finds.connect("song", self.__on_found_song)
        self.finds.connect("all", lambda x, typed: self.show_found(typed))
        self.__gear = IconButton("settings", "Preferences", 20, chosen=True)
        self.__gear.connect("clicked", lambda x: self.show_settings())
        header.pack_end(self.__gear)
        self.__volume = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0, 1, 0.05)
        self.__volume.set_draw_value(False)
        self.__volume.set_size_request(90, -1)
        self.__volume.set_valign(Gtk.Align.CENTER)
        self.__volume.set_margin_end(8)
        self.__volume.get_style_context().add_class("volume")
        self.__volume.get_accessible().set_name("Volume")
        self.__volume.set_value(App().player.volume)
        self.__volume.connect("value-changed", lambda x: App().player
                              .set_volume(x.get_value()))
        header.pack_end(self.__if_room(self.__volume))
        self.__buttons = {}
        for (name, tip, action) in (
                ("shuffle", "Mix what follows", self.toggle_shuffle),
                ("next", "Next", lambda *x: App().player.next()),
                ("play", "Play", lambda *x: App().player.play_pause()),
                ("prev", "Previous", lambda *x: App().player.prev()),
                ("star", "Give this song a star (Ctrl+S)",
                 self.star_current)):
            button = IconButton(name, tip, 25 if name == "play" else 21)
            button.connect("clicked", action)
            header.pack_end(button)
            self.__buttons[name] = button

        bar = Bar(header)

        def on_centred(*ignore):
            # The mark in the middle of the line has the button on it, and a
            # right click on a song the rest
            for button in self.__buttons.values():
                button.set_no_show_all(True)
                button.set_visible(not self.line.is_centred)
            bar.set_leaving([] if self.line.is_centred else
                            [self.__buttons[name] for name in (
                                "shuffle", "star", "prev", "next", "play")])
        App().settings.connect("changed::line-centred", on_centred)
        on_centred()
        return bar

    def __if_room(self, widget):
        """
            Something that steps aside in a narrow window
            @param widget as Gtk.Widget
            @return Gtk.Widget
        """
        squeezer = Handy.Squeezer()
        squeezer.set_homogeneous(False)
        squeezer.set_transition_type(Handy.SqueezerTransitionType.NONE)
        squeezer.add(widget)
        squeezer.add(Gtk.Box())
        return squeezer

    def __go(self, page, remember=True, again=False):
        """
            Show a page
            @param page as (str, str)
            @param remember as bool => so that one can come back
            @param again as bool => the same page, read again
        """
        if not again:
            self.stage.close()
        if page == self.__page:
            return
        if remember and self.__page is not None:
            self.__trail.append(self.__page)
            del self.__trail[:-20]
        self.__page = page
        (kind, name) = page
        for (place, button) in self.__places.items():
            button.set_on(kind == "page" and place == name)
        self.__gear.set_on(kind == "settings")
        self.__back.set_visible(kind != "page")
        if kind != "page":
            self.__say_nothing(False)
        # It lies on nothing: these pages begin below it. The preferences
        # have room of their own there
        for part in (self.__wall, self.songs, self.missing):
            part.set_margin_top(0 if kind == "page" else 64)
        self.__rows = []
        try:
            SqlCursor.add(App().db)
            getattr(self, "_%s__show_%s" % ("WallWindow", kind))(name)
        except Exception as e:
            Logger.error("WallWindow::__go(): %s: %s", page, e)
            raise
        finally:
            SqlCursor.remove(App().db)

    def __show_page(self, name):
        """
            Show one of the places
            @param name as str
        """
        self.__title = dict((p[0], p[2]) for p in PLACES)[name]
        if name == "songs":
            self.__rows = self.library.songs()
            self.songs.show_rows(self.__rows)
            self.songs.set_playing(App().player.current_track.id or 0)
            if self.__rows:
                self.__say_nothing(False)
                self.__stack.set_visible_child_name("songs")
                return
            # A list of no songs is a blank page: the empty wall says why
        order = self.order_of(name)
        signs = []
        if name == "songs":
            tiles = []
        elif name == "playlists":
            tiles = [t for t in (self.__make_playlist(i, n) for (i, n) in
                                 App().playlists.get()) if t is not None]
        else:
            tiles = self.library.page(name, order, True)
            if not self.is_shelved and order not in (wall_order.AZ,
                                                     wall_order.ZA):
                # Months and heaps are signs for the sphere, not tiles
                (tiles, signs) = wall_order.apart(tiles)
        self.space.signs = signs
        # All around, the newest are enough: the wall has the rest
        self.space.enough = 400 if (name, order) == (
            "recent", wall_order.NEWEST) else 4000
        self.canvas.letters = App().settings.get_value(
            "wall-letters").get_string()
        self.canvas.square = App().settings.get_value(
            "wall-letters-square").get_boolean()
        # No music at all: that is said in the middle, with a button
        reading = App().scanner.is_locked()
        self.canvas.show_tiles(tiles, [], EMPTY.get(
            name, READING % ("songs will stand" if name == "songs" else
                             "covers will hang") if reading else ""),
            name == "favourites", self.is_shelved)
        self.__say_nothing(not tiles and not reading and name not in EMPTY)
        self.corner.show_order(order, wall_order.ORDERS.get(name, ()),
                               self.is_shelved)
        self.__stack.set_visible_child_name("wall")

    def __say_nothing(self, yes):
        """
            Say in the middle of an empty wall that there is no music yet,
            and offer the way to the folder
            @param yes as bool
        """
        if not yes and self.__choose.has_focus():
            # The keyboard doesn't stay on what is gone
            if self.__stack.get_visible_child_name() == "wall":
                self.canvas.grab_focus()
            else:
                self.set_focus(None)
        self.__nothing.set_visible(yes)

    def __on_choose(self, button):
        """
            To where the music folder is chosen
            @param button as Gtk.Button
        """
        self.show_settings("music")
        if self.__by_keys:
            # The keyboard goes along, to the part that opened
            self.settings.chapters["music"].grab_focus()

    def __show_letters(self, name):
        """
            All letters, months or heaps of a page at once
            @param name as str
        """
        self.canvas.letters = App().settings.get_value(
            "wall-letters").get_string()
        self.canvas.square = App().settings.get_value(
            "wall-letters-square").get_boolean()
        self.canvas.show_tiles([t for t in self.library.page(
            name, self.order_of(name), True) if t.kind == "mark"],
            whole=True)
        self.__stack.set_visible_child_name("wall")

    def __on_mark(self, widget, tile):
        """
            A letter was pressed: all of them show, and the next press goes
            to the one that is chosen
            @param widget as Gtk.Widget
            @param tile as Tile
        """
        (kind, name) = self.__page
        if kind == "page" and name in wall_order.ORDERS:
            self.__go(("letters", name))
        elif kind == "letters":
            self.go_back()
            for mark in self.canvas.tiles:
                if mark.kind == "mark" and mark.name == tile.name:
                    self.canvas.go_to(mark)
            self.space.go_to(tile.name)

    @property
    def is_shelved(self):
        return App().settings.get_value("wall-shelves").get_boolean()

    def order_of(self, page):
        """
            How a page is sorted
            @param page as str
            @return str/None => None: this page can't be sorted
        """
        if page not in wall_order.ORDERS:
            return None
        chosen = dict(App().settings.get_value("wall-orders")).get(page)
        return chosen if chosen in wall_order.ORDERS[page] else\
            wall_order.ORDERS[page][0]

    def __on_wanted(self, corner, what):
        """
            The tool in the corner
            @param corner as Corner
            @param what as str
        """
        if what in ("wall", "shelves"):
            self.shelve(what == "shelves")
        elif what == "equalizer":
            self.__go(("equalizer", ""))
        else:
            self.sort(what)

    def sort(self, order):
        """
            Sort the page that is open
            @param order as str
        """
        (kind, name) = self.__page
        if kind != "page" or order not in wall_order.ORDERS.get(name, ()):
            return
        orders = dict(App().settings.get_value("wall-orders"))
        orders[name] = order
        App().settings.set_value("wall-orders", GLib.Variant("a{ss}", orders))
        self.__show_page(name)

    def shelve(self, yes):
        """
            Hang the wall as shelves, or as it was
            @param yes as bool
        """
        App().settings.set_value("wall-shelves", GLib.Variant("b", yes))
        (kind, name) = self.__page
        if kind == "page":
            self.__show_page(name)

    def show_settings(self, part=None):
        """
            Show the preferences, or go back from them
            @param part as str/None => one part of them, see PARTS there.
                   None: the one that was open last
        """
        here = ("settings", "")
        if part is not None:
            self.settings.show_part(part)
            if self.__page == here:
                return
            if self.__trail and self.__trail[-1] == here:
                self.go_back()
                return
        if self.__page != here:
            if part is None and self.__page == ("page", "recent") and\
                    not self.canvas.tiles:
                # An empty wall: they come to choose their music folder
                self.settings.show_part("music")
            self.__go(here)
        elif self.__trail:
            self.go_back()
        else:
            self.show_page("recent")

    def show_tool(self):
        """
            Show the wall, with the tool open on it: the wall one came from,
            if there is one
        """
        walls = [name for (kind, name) in self.__trail
                 if kind == "page" and name in wall_order.ORDERS]
        self.show_page(walls[-1] if walls else "recent")
        self.corner.point_out(self.__by_keys)

    def __show_settings(self, name):
        self.__title = "Preferences"
        self.settings.refresh()
        self.__stack.set_visible_child_name("settings")

    def __show_missing(self, name):
        self.__title = "Covers and names"
        self.missing.show_all_wanting()
        self.__stack.set_visible_child_name("missing")

    def __show_lookup(self, name):
        """
            What one cover or song could be
            @param name as (Tile, [Row])
        """
        self.__title = "Covers and names"
        self.missing.show_one(*name)
        self.__stack.set_visible_child_name("missing")

    def __on_accent(self, *ignore):
        """
            The desktop's colour is another, or somebody chose it, or grey
        """
        self.__colours.load_from_data(colours().encode("utf-8"))
        # Some things are marked in another way on a colour than on white
        if accent.is_chosen:
            self.get_style_context().add_class("tinted")
        else:
            self.get_style_context().remove_class("tinted")

    def __on_ground_color(self, color):
        """
            Another cover plays: one of the grounds is its colour
            @param color as str
        """
        self.settings.show_color(color)
        self.__stand()

    def __stand(self):
        """
            What is chosen has to be seen on the ground that lies there now
        """
        accent.stand_on(lightest(self.ground.name, self.ground.color))

    def __on_setting(self, page, what):
        """
            A preference was changed that the window has to know
            @param page as SettingsPage
            @param what as str
        """
        if what == "pitch":
            pitch = App().settings.get_value("cover-pitch").get_int32()
            self.canvas.set_pitch(pitch)
            if self.space.is_one_size:
                self.space.set_pitch(pitch)
            self.corner.update()
        elif what == "ground":
            self.ground.choose(App().settings.get_value("wall-ground")
                               .get_string())
            self.__stand()
        elif what == "internet":
            # Switched off, nothing that is under way goes on
            self.gallery.stop()
            self.gallery.start()
            if self.missing.search.is_running:
                self.missing.search.stop()
        elif what == "tool":
            self.show_tool()
        elif what == "missing":
            self.__go(("missing", ""))
        elif what == "equalizer":
            self.__go(("equalizer", ""))
        elif what == "home":
            Gtk.show_uri_on_window(self, HOME, Gdk.CURRENT_TIME)
        elif what == "licence":
            here = "/usr/share/common-licenses/GPL-3"
            Gtk.show_uri_on_window(
                self, "file://" + here if exists(here) else
                "https://www.gnu.org/licenses/gpl-3.0.html",
                Gdk.CURRENT_TIME)

    def __on_lists_renewed(self, link):
        """
            The phone brought other lists or stars
            @param link as Link
        """
        self.__update_star()
        if self.__page in (("page", "playlists"), ("page", "favourites")):
            self.reload()
        self.canvas.refresh_stars()

    def __on_played_elsewhere(self, together):
        """
            Another device played something: that counts here too
            @param together as Together
        """
        if self.__page == ("page", "popular"):
            self.reload()

    def __on_covers_given(self, gallery, uris):
        """
            Another device chose covers for these songs
            @param gallery as Gallery
            @param uris as [str]
        """
        from glob import glob
        from hashlib import md5
        from os import unlink
        for uri in uris:
            for kept in glob("%s/song2-%s_*" % (CACHE_PATH, md5(
                    uri.encode("utf-8")).hexdigest())):
                unlink(kept)
            track = Track(App().tracks.get_id_by_uri(uri))
            if track.id is None or track.album is None:
                continue
            App().album_art.uncache(track.album)
            self.covers.forget("t%s" % track.id)
            self.covers.forget("a%s" % track.album.id)
        self.canvas.queue_draw()

    def __on_names_renewed(self, page, proposals):
        """
            Songs have other names or covers: read them again
            @param page as MissingPage
            @param proposals as [Proposal]
        """
        from glob import glob
        from hashlib import md5
        from os import unlink
        uris = []
        for proposal in proposals:
            for row in proposal.rows:
                # A cover alone changes no song. One that is read again gets
                # another number, and what waits in the queue is lost
                if getattr(proposal, "names", True):
                    uris.append(row.uri)
                for kept in glob("%s/song2-%s_*" % (CACHE_PATH, md5(
                        row.uri.encode("utf-8")).hexdigest())):
                    unlink(kept)
            if proposal.tile.album_id:
                App().album_art.uncache(Album(proposal.tile.album_id))
            self.covers.forget(proposal.tile.key)
        # What waits in the queue is known by numbers, and they change
        wanted = set(uris)
        self.__stale = [
            (album, [t.uri for t in album.tracks]) for album in
            App().player.albums
            if any(t.uri in wanted for t in album.tracks)] if wanted else []
        self.library.renew(uris)
        GLib.idle_add(self.reload)

    def __give_queue_back(self):
        """
            Songs that were read again go on waiting, under their new numbers
        """
        (stale, self.__stale) = (self.__stale, [])
        player = App().player
        now = player.current_track
        for (album, uris) in stale:
            rows = self.library.rows_for_uris(uris)
            tracks = [Track(rows[u].track_id, album) for u in uris
                      if u in rows]
            if not tracks:
                continue
            album.set_tracks(tracks, False)
            for track in tracks:
                if track.uri == now.uri:
                    player.renew_current(track)

    def __show_artist(self, name):
        """
            Show an artist: portrait, songs and albums
            @param name as str
        """
        rows = self.library.rows_for_artist(name)
        self.__title = name
        self.__show_lists(rows, name)

    def __show_found(self, typed):
        """
            Show what a search finds
            @param typed as str
        """
        (artists, album_ids, track_ids, name) = self.library.search(typed)
        self.__title = "Your search"
        rows = self.library.rows_for_ids(track_ids)
        artist = artists[0] if artists and plain(artists[0]) == plain(
            name or typed) else None
        self.__show_lists(rows, artist, album_ids)

    def __show_lists(self, rows, artist=None, album_ids=None):
        """
            Show songs as a list, with a portrait before and albums after
            @param rows as [Row]
            @param artist as str
            @param album_ids as [int]
        """
        self.__rows = rows
        heads = []
        if artist is not None:
            heads.append(Tile("head", name=artist, count=len(rows)))
        if rows:
            heads.append(make_list(rows))
        if album_ids is None:
            album_ids = list(dict.fromkeys(row.album_id for row in rows
                                           if row.album))
        self.canvas.show_tiles(self.library.tiles_for_albums(album_ids),
                               heads, "Nothing found.")
        self.__stack.set_visible_child_name("wall")

    def __show_all_songs(self):
        """
            Show every song of this page as a plain list
        """
        self.__trail.append(self.__page)
        self.__whole = (self.__title, self.__rows)
        self.__page = ("list", self.__title)
        self.__show_list(self.__title)

    def __show_list(self, name):
        """
            Show the songs of an artist or a search as a plain list
            @param name as str
        """
        (self.__title, self.__rows) = self.__whole
        self.songs.show_rows(self.__rows)
        self.songs.set_playing(App().player.current_track.id or 0)
        self.__stack.set_visible_child_name("songs")

    def __make_playlist(self, playlist_id, name):
        """
            A playlist as a picture
            @param playlist_id as int
            @param name as str
            @return Tile/None
        """
        track_ids = App().playlists.get_track_ids(playlist_id)
        rows = self.library.rows_for_ids(track_ids)
        first = rows[0] if rows else None
        tile = Tile("playlist", first.album_id if first and first.album
                    else 0, first.track_id if first else 0, name,
                    "Playlist", None, len(rows), False,
                    [row.track_id for row in rows])
        tile.rows = rows
        tile.year = playlist_id
        return tile

    def __show_view(self, types, data=None, storage_type=None):
        """
            What the engine asks for in the old window's words
            @param types as [int]
            @param data as object
        """
        if types and types[0] == Type.SEARCH:
            self.__focus_search(data or None)
        elif types and types[0] == Type.ARTISTS and data:
            self.show_artist(App().artists.get_name(data[0]))
        elif types and types[0] == Type.EQUALIZER:
            self.__go(("equalizer", ""))

    def __show_equalizer(self, name):
        self.__title = "Equalizer"
        self.__stack.set_visible_child_name("equalizer")
        self.columns.show_now()

    def __tiles_to_hang(self):
        """
            Whose covers stand in the equalizer: what hangs on the wall, or
            else the newest
            @return [Tile]
        """
        return [t for t in self.canvas.tiles if t.is_music] or\
            self.library.page("recent")

    def offer_pictures(self):
        """
            Pictures of the artists are a big download: ask, and only once
        """
        settings = App().settings
        if settings.get_value("artist-pictures-offered").get_boolean() or\
                settings.get_value("artist-pictures").get_boolean() or\
                not settings.get_value("network-access").get_boolean():
            return

        def counted(artists, missing):
            if missing < FEW:
                return

            def done(yes):
                settings.set_value("artist-pictures-offered",
                                   GLib.Variant("b", True))
                offer.destroy()
                if yes:
                    settings.set_value("artist-pictures",
                                       GLib.Variant("b", True))
            offer = pictures_offer(missing, done)
            self.__say(offer)
        self.gallery.count(counted)

    def __say(self, offer):
        """
            A message at the lower edge of the wall, above the tool where
            that lies there
            @param offer as Offer
        """
        if self.offer is not None and self.offer.get_mapped():
            # One after the other: the newer one is what counts
            self.offer.destroy()
        self.offer = offer
        self.__place_offer()
        self.__overlay.add_overlay(offer)
        offer.show_all()

    def __place_offer(self):
        if self.offer is not None:
            self.offer.set_margin_bottom(82 if self.line.is_upright else 26)

    def ask_for_news(self, get=fetch):
        """
            Is there a newer version? Only for those who want to know
            @param get as callable => stands in for the web in tests
            @return bool => ask me again
        """
        settings = App().settings
        if not settings.get_value("tell-news").get_boolean() or\
                not settings.get_value("network-access").get_boolean() or\
                not is_due(settings.get_value("news-asked").get_int64(),
                           int(time())):
            return True
        settings.set_value("news-asked", GLib.Variant("x", int(time())))

        def tell(version):
            if version is None or not is_newer(version, VERSION):
                return False
            self.settings.tell(version)
            if version == settings.get_value("news-told").get_string():
                return False

            def done(yes):
                settings.set_value("news-told", GLib.Variant("s", version))
                offer.destroy()
                if yes:
                    Gtk.show_uri_on_window(self, HOME, Gdk.CURRENT_TIME)
            offer = Offer(
                "Canzone %s is there" % version, "You have %s. Its page says "
                "what is new, and has the file to download." % VERSION,
                "Not now", "Its page", done)
            self.__say(offer)
            return False
        Thread(target=lambda: GLib.idle_add(tell, newest(AGENT, get)),
               daemon=True).start()
        return True

    def __add_overlay(self, widget):
        """
            Show a message over the wall
            @param widget as Gtk.Widget
        """
        self.__overlay.add_overlay(widget)

    def __focus_search(self, text=None):
        """
            Go to the search
            @param text as str
        """
        self.__entry.grab_focus()
        if text:
            self.__entry.set_text(text)
            self.__entry.set_position(-1)

#######################
# PRIVATE: PLAYING    #
#######################
    def __play(self, albums, at, track_id=0):
        """
            Play an album, the others follow
            @param albums as [Album]
            @param at as int
            @param track_id as int => begin with this song
        """
        album = albums[at]
        if not album.tracks:
            return
        track = album.tracks[0]
        for t in album.tracks:
            if t.id == track_id:
                track = t
        self.__order = None
        if self.__buttons["shuffle"].is_on:
            others = albums[:at] + albums[at + 1:]
            self.__order = list(albums)
            shuffle(others)
            albums = [album] + others
        self.line.source = self.__title
        App().player.play_track_for_albums(track, albums)

    def __on_play(self, canvas, tile, track_id):
        """
            Play a picture, and what hangs after it
            @param canvas as WallCanvas
            @param tile as Tile
            @param track_id as int
        """
        if tile.kind == "playlist":
            ids = [row.track_id for row in tile.rows]
            self.__title = tile.name
            self.__play_rows(tile.rows, ids.index(track_id)
                             if track_id in ids else 0)
            return
        tiles = [t for t in self.canvas.tiles if t.is_music]
        if tile not in tiles:
            tiles = [tile]
        at = tiles.index(tile)
        start = max(0, at - BEHIND)
        SqlCursor.add(App().db)
        albums = self.library.albums_for(tiles[start:at + AHEAD])
        SqlCursor.remove(App().db)
        self.__play(albums, at - start, track_id)

    def __play_rows(self, rows, at):
        """
            Play a song from a list, and the songs after it
            @param rows as [Row]
            @param at as int
        """
        if not rows:
            return
        start = max(0, at - BEHIND)
        SqlCursor.add(App().db)
        albums = self.library.albums_for([
            self.library.tile_for_rows([row])
            for row in rows[start:at + AHEAD]])
        SqlCursor.remove(App().db)
        self.__play(albums, at - start)

    def play_again(self, at=-1):
        """
            Go back to a song that played before. What came after it follows
            once more, then the song that plays now, and the rest
            @param at as int => its place in the past
            @return bool => False if there is none
        """
        songs = [uri for (uri, when) in self.past.songs]
        if not songs:
            return False
        at = at % len(songs)
        SqlCursor.add(App().db)
        try:
            rows = self.library.rows_for_uris(songs[at:])
            wanted = [rows[uri] for uri in songs[at:] if uri in rows]
            if not wanted:
                return False
            albums = self.library.albums_for(
                [self.library.tile_for_rows([row]) for row in wanted])
            player = App().player
            current = player.current_track
            if current.id is not None:
                queue = player.albums
                ids = [track.id for track in current.album.tracks]
                left = self.library.rows_for_ids(
                    ids[ids.index(current.id):] if current.id in ids
                    else [current.id])
                if left:
                    albums.append(self.library.album_for(
                        self.library.tile_for_rows(left)))
                albums += queue[queue.index(current.album) + 1:]\
                    if current.album in queue else queue
        finally:
            SqlCursor.remove(App().db)
        self.past.cut(at)
        self.__order = None
        App().player.play_track_for_albums(albums[0].tracks[0], albums)
        return True

    def __on_play_row(self, widget, i):
        self.__play_rows(self.__rows, i)

    def __on_found_album(self, finds, album_id):
        tiles = self.library.tiles_for_albums(
            [album_id] + [i for i in finds.album_ids if i != album_id])
        self.__title = "Your search"
        self.__play(self.library.albums_for(tiles), 0)

    def __on_found_song(self, finds, track_id):
        rows = self.library.rows_for_ids(finds.track_ids)
        self.__title = "Your search"
        self.__play_rows(rows, [r.track_id for r in rows].index(track_id))

    def toggle_shuffle(self, *ignore):
        """
            Mix what follows, or put it back in order. Songs of an album
            stay together
        """
        button = self.__buttons["shuffle"]
        button.set_on(not button.is_on)
        player = App().player
        albums = player.albums
        current = player.current_track.album
        if player.current_track.id is None or current not in albums:
            return
        if button.is_on:
            self.__order = list(albums)
            others = [a for a in albums if a is not current]
            shuffle(others)
            player.set_albums([current] + others)
        elif self.__order is not None and current in self.__order:
            player.set_albums(self.__order)
            self.__order = None

    def __play_next(self, tile, row):
        """
            Put something right after what plays
            @param tile as Tile
            @param row as Row
        """
        player = App().player
        album = self.library.album_for(
            tile if row is None else self.library.tile_for_rows([row]))
        if player.current_track.id is None:
            self.__play([album], 0)
            return
        albums = player.albums
        current = player.current_track.album
        at = albums.index(current) + 1 if current in albums else 0
        albums.insert(at, album)
        player.set_albums(albums)

    def star_current(self, *ignore):
        """
            Give the song that plays a star, or take it
        """
        track_id = App().player.current_track.id
        rows = self.library.rows_for_ids([track_id] if track_id else [])
        if rows:
            self.__on_star_row(None, rows[0])

#######################
# PRIVATE: STARS      #
#######################
    def __on_star(self, canvas, tile):
        """
            A cover's star was clicked
            @param canvas as WallCanvas
            @param tile as Tile
        """
        if tile.kind == "playlist":
            return
        self.library.set_star(tile, not tile.starred)
        self.canvas.refresh_stars()
        self.__update_star()

    def __on_star_row(self, widget, row):
        """
            A song's star was clicked
            @param widget as Gtk.Widget
            @param row as Row
        """
        self.library.set_star_for_row(row, not row.starred)
        for tile in self.canvas.tiles:
            if tile.track_id == row.track_id and tile.count == 1:
                tile.starred = row.starred
        for other in self.__rows:
            if other.track_id == row.track_id:
                other.starred = row.starred
        self.songs.update_star(row.track_id, row.starred)
        self.canvas.refresh_stars()
        self.__update_star()

    def __update_star(self):
        """
            Show on the button if the song that plays has a star
        """
        if hasattr(self, "desk"):
            self.desk.tell()
        track_id = App().player.current_track.id
        on = bool(track_id) and self.library.is_starred(track_id)
        button = self.__buttons["star"]
        button.set_on(on)
        button.set_icon("star-full" if on else "star",
                        "Take this song's star (Ctrl+S)" if on else
                        "Give this song a star (Ctrl+S)")

#######################
# PRIVATE: THE MENU   #
#######################
    def __on_menu(self, widget, tile, row):
        """
            Show what can be done with a cover or a song
            @param widget as Gtk.Widget
            @param tile as Tile
            @param row as Row
        """
        if tile is not None and tile.kind in ("artist", "head", "list") and\
                row is None:
            return
        menu = Gtk.Menu()

        def add(label, action, into=menu):
            item = Gtk.MenuItem.new_with_label(label)
            item.connect("activate", lambda x: action())
            into.append(item)
            return item

        rows = [row] if row is not None else self.library.rows_for(tile)\
            if tile.kind != "playlist" else tile.rows
        if row is None:
            add("Play", lambda: self.__on_play(None, tile, 0))
        if tile is None or tile.kind != "playlist":
            add("Play next", lambda: self.__play_next(tile, row))
        if row is not None:
            add("Take its star" if row.starred else "Give it a star",
                lambda: self.__on_star_row(None, row))
        elif tile.kind != "playlist":
            add("Take its star" if tile.starred else "Give it a star",
                lambda: self.__on_star(None, tile))
        if widget is self.line:
            add("Put them back in order" if self.__buttons["shuffle"].is_on
                else "Mix what follows", self.toggle_shuffle)
        lists = Gtk.Menu()
        for (playlist_id, name) in App().playlists.get():
            add(name, lambda i=playlist_id: self.__add_to_list(i, rows),
                lists)
        if lists.get_children():
            lists.append(Gtk.SeparatorMenuItem())
        add("New playlist\u2026", lambda: self.__new_list(rows), lists)
        item = add("Add to playlist", lambda: None)
        item.set_submenu(lists)
        if rows and (tile is None or tile.kind != "playlist"):
            add("Look up its cover and names\u2026", lambda: self.__go(
                ("lookup", (tile if row is None else
                            self.library.tile_for_rows([row]), rows))))
        if rows:
            add("Show the file", lambda: self.__show_file(rows[0]))
        if tile is not None and tile.kind == "playlist":
            add("Rename\u2026", lambda: self.__rename_list(tile))
            add("Remove this playlist", lambda: self.__remove_list(tile))
        menu.show_all()
        menu.attach_to_widget(self)
        menu.popup_at_pointer(None)

    def __add_to_list(self, playlist_id, rows):
        """
            Add songs to a playlist
            @param playlist_id as int
            @param rows as [Row]
        """
        App().playlists.add_tracks(
            playlist_id, [Track(row.track_id) for row in rows], True)
        if self.__page == ("page", "playlists"):
            self.reload()

    def __new_list(self, rows):
        name = self.__ask("New playlist", "")
        if name:
            self.__add_to_list(App().playlists.add(name), rows)

    def __rename_list(self, tile):
        name = self.__ask("Rename playlist", tile.name)
        if name:
            App().playlists.rename(tile.year, name)
            self.reload()

    def __remove_list(self, tile):
        """
            Remove a playlist, once more asked for. The songs stay
            @param tile as Tile
        """
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text="Remove the playlist \u201c%s\u201d?" % tile.name)
        dialog.format_secondary_text("The songs themselves stay.")
        dialog.add_buttons("Keep it", Gtk.ResponseType.CANCEL,
                           "Remove it", Gtk.ResponseType.OK)
        if dialog.run() == Gtk.ResponseType.OK:
            App().playlists.remove(tile.year)
            self.reload()
        dialog.destroy()

    def __ask(self, title, text):
        """
            Ask for a name
            @param title as str
            @param text as str
            @return str/None
        """
        dialog = Gtk.Dialog(title=title, transient_for=self, modal=True,
                            use_header_bar=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                           "Save", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        entry = Gtk.Entry(text=text, activates_default=True, margin=18,
                          width_chars=34, placeholder_text="Its name")
        dialog.get_content_area().add(entry)
        dialog.show_all()
        answer = dialog.run()
        name = entry.get_text().strip()
        dialog.destroy()
        return name if answer == Gtk.ResponseType.OK and name else None

    def __show_file(self, row):
        """
            Show a song in the file manager
            @param row as Row
        """
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            bus.call("org.freedesktop.FileManager1",
                     "/org/freedesktop/FileManager1",
                     "org.freedesktop.FileManager1", "ShowItems",
                     GLib.Variant("(ass)", ([row.uri], "")), None,
                     Gio.DBusCallFlags.NONE, -1, None, None)
        except Exception as e:
            Logger.error("WallWindow::__show_file(): %s", e)

#######################
# PRIVATE: EVENTS     #
#######################
    def __update_player(self):
        """
            Show what plays, everywhere it is shown
        """
        player = App().player
        track = player.current_track
        plays = track.id is not None
        rows = self.library.rows_for_ids([track.id] if plays and
                                         track.id >= 0 else [])
        name = rows[0].name if rows else track.name if plays else ""
        artists = rows[0].artists if rows else ", ".join(
            a for a in track.artists if a != "Unknown") if plays else ""
        self.ground.play(rows[0].key if rows else None)
        self.set_title("%s - %s" % (artists, name) if artists else
                       name or NAME)
        for name in ("star", "prev", "play", "next"):
            self.__buttons[name].set_sensitive(plays)
        self.__roll.set_sensitive(plays)
        self.canvas.set_playing(track.album_id if plays else 0,
                                track.id if plays else 0, player.is_playing)
        self.space.set_playing(track.album_id if plays else 0,
                               track.id if plays else 0, player.is_playing)
        self.songs.set_playing(track.id if plays else 0)
        self.__on_status_changed(player)
        self.__update_star()

    def __on_current_changed(self, player):
        self.__update_player()
        track = player.current_track
        if track.id is not None and player.is_playing and\
                track.uri != self.__said:
            rows = self.library.rows_for_ids([track.id] if track.id >= 0
                                             else [])
            if rows:
                self.strip.say(rows[0].name, rows[0].artists, rows[0].key,
                               rows[0].record)
        self.__said = track.uri if track.id is not None else None

    def __on_status_changed(self, player):
        plays = player.is_playing
        self.__buttons["play"].set_icon("pause" if plays else "play",
                                        "Pause" if plays else "Play")
        track = player.current_track
        self.canvas.set_playing(track.album_id if track.id else 0,
                                track.id or 0, plays)
        self.space.set_playing(track.album_id if track.id else 0,
                               track.id or 0, plays)

    def __on_first_size(self, canvas, allocation):
        """
            The window has its size: the shape it had last time comes back
            @param canvas as WallCanvas
            @param allocation as Gdk.Rectangle
        """
        if allocation.width < 200:
            return
        self.canvas.disconnect(self.__first)
        shape = App().settings.get_value("wall-shape").get_string()
        if shape in NAMES[1:]:
            GLib.idle_add(lambda: self.space.set_shape(shape, True) and
                          False)

    def __on_volume_changed(self, player):
        if abs(self.__volume.get_value() - player.volume) > 0.01:
            self.__volume.set_value(player.volume)

    def __on_scan_finished(self, scanner, track_ids):
        """
            New music may have come in
            @param scanner as CollectionScanner
            @param track_ids as [int]
        """
        self.__give_queue_back()
        # Also after one that only took songs away. Not behind the drawing:
        # a large window draws for seconds, and "Reading your music" stays
        GLib.idle_add(self.reload, priority=GLib.PRIORITY_DEFAULT)

    def __on_library_updated(self, *ignore):
        """
            While a newcomer's music is read the first covers hang already
        """
        if len(self.canvas.tiles) < 60 and self.__update_id is None and\
                self.__page == ("page", "recent"):
            def show():
                self.__update_id = None
                self.reload()
                return False
            self.__update_id = GLib.timeout_add(2500, show)

    def __on_key_press(self, window, event):
        """
            Space plays, arrows move, letters search
            @param window as Gtk.Window
            @param event as Gdk.EventKey
        """
        control = event.state & Gdk.ModifierType.CONTROL_MASK
        alt = event.state & Gdk.ModifierType.MOD1_MASK
        key = event.keyval
        if control and key in (Gdk.KEY_s, Gdk.KEY_S):
            self.star_current()
            return True
        if key in (Gdk.KEY_F11,):
            self.__fill_screen()
            return True
        if control and key in (Gdk.KEY_Down, Gdk.KEY_Up):
            (self.stage.open if key == Gdk.KEY_Down else self.stage.close)()
            return True
        if key in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_F6):
            self.__go_by_keys(True)
        if key == Gdk.KEY_Tab and not control and not alt and\
                self.__nothing.get_mapped():
            if self.get_focus() in (None, self.canvas):
                # On an empty wall the first Tab goes to its one button
                self.__choose.grab_focus()
                return True
            if self.__choose.has_focus():
                # And the next one on to the title bar, as from the wall:
                # the bare wall between them would only send it back
                self.canvas.grab_focus()
        if self.__entry.has_focus():
            return False
        focus = self.get_focus()
        if not control and not alt and (isinstance(focus, (
                Gtk.Switch, Gtk.Button, Gtk.Scale, Gtk.Entry)) and key in (
                Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down) or
                (isinstance(focus, Gtk.Entry) or self.__by_keys and
                 isinstance(focus, (Gtk.Switch, Gtk.Button, Gtk.Expander)))
                and key in (Gdk.KEY_space, Gdk.KEY_Return)):
            # They are for what the keyboard stands on. A button that was
            # clicked with the mouse doesn't count: space stops the music
            return False
        if alt and key == Gdk.KEY_Left:
            self.go_back()
            return True
        if control or alt:
            return False
        on_wall = self.__stack.get_visible_child_name() == "wall"
        player = App().player
        if key == Gdk.KEY_space:
            player.play_pause()
        elif self.__page == ("equalizer", "") and self.columns.stand\
                .take_key(key, event.state & Gdk.ModifierType.SHIFT_MASK):
            pass
        elif key in (Gdk.KEY_Left, Gdk.KEY_Right) and\
                player.current_track.id is not None:
            player.seek(max(0, int(player.position + (
                10000 if key == Gdk.KEY_Right else -10000))))
        elif key == Gdk.KEY_Escape and self.stage.is_open:
            self.stage.close()
        elif key == Gdk.KEY_F6 and on_wall and self.space.is_usable:
            # An artist's page and what a search found hang on the wall
            # too, but the tool has nothing to say about them
            self.corner.take_keys()
        elif key == Gdk.KEY_Escape and self.corner.has_keys:
            self.canvas.grab_focus()
            self.corner.wake()
        elif key == Gdk.KEY_Escape:
            if not (on_wall and self.canvas.close_opened()):
                self.go_back()
        elif self.__page == ("settings", "") and key in (Gdk.KEY_Down,
                                                         Gdk.KEY_Up):
            self.settings.step(1 if key == Gdk.KEY_Down else -1)
        elif on_wall and self.space.is_shown and key in MOVES:
            self.space.move_by(*MOVES[key])
        elif on_wall and key in (Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            self.canvas.scroll_by(1 if key == Gdk.KEY_Page_Down else -1)
        elif on_wall and key in (Gdk.KEY_Down, Gdk.KEY_Up):
            self.canvas.scroll_by(0.25 if key == Gdk.KEY_Down else -0.25)
        elif on_wall and key in (Gdk.KEY_Home, Gdk.KEY_End):
            self.canvas.scroll_by(1000 if key == Gdk.KEY_End else -1000)
        else:
            letter = chr(Gdk.keyval_to_unicode(key) or 0)
            if letter == "/":
                self.__focus_search()
            elif letter.isalnum():
                self.__focus_search(letter)
            else:
                return False
        return True

    def __on_place(self, over, child, rectangle):
        """
            Give what lies over the window its place
            @param over as Gtk.Overlay
            @param child as Gtk.Widget
            @param rectangle as Gdk.Rectangle
            @return (bool, Gdk.Rectangle)
        """
        if child not in (self.finds, self.stage):
            return False
        (rectangle.x, rectangle.y, rectangle.width, rectangle.height) =\
            child.place(over)
        return True

    def __on_stage_changed(self, stage):
        """
            The stage rolled down or up
            @param stage as Stage
        """
        self.__roll.set_icon("up" if stage.is_open else "down",
                             "Back to the wall (Escape)" if stage.is_open
                             else "Only the artwork (Ctrl+Down)")
        # What nobody can see needn't be drawn
        self.__overlay.set_child_visible(not stage.covers_all)
        if not stage.is_open and not stage.get_visible():
            self.canvas.grab_focus()

    def __on_moved(self, controller, x, y):
        """
            The mouse moved anywhere in the window
            @param controller as Gtk.EventControllerMotion
            @param x as float
            @param y as float
        """
        if self.stage.is_open and (x, y) != self.__moved_to:
            self.stage.wake()
        self.__moved_to = (x, y)

    def __go_by_keys(self, yes):
        """
            Somebody goes about with the keyboard, or with the mouse: only
            the first needs to see where the keyboard stands
            @param yes as bool
        """
        self.__by_keys = yes
        context = self.get_style_context()
        (context.add_class if yes else context.remove_class)("keys")

    def __on_page_shown(self, stack, *ignore):
        """
            A new page hands the keyboard to its first button, and the space
            bar, meant to stop the music, would press it. Whoever uses the
            mouse keeps the keyboard for the music
            @param stack as Gtk.Stack
        """
        focus = self.get_focus()
        if self.__by_keys or focus is not None and\
                not focus.is_ancestor(stack):
            return
        if stack.get_visible_child_name() == "wall":
            self.canvas.grab_focus()
        else:
            self.set_focus(None)

    def __fill_screen(self):
        """
            Fill the screen, or go back to a window
        """
        (self.unfullscreen if self.__is_full else self.fullscreen)()

    def __on_pressed_anywhere(self, gesture, count, x, y):
        """
            Any press in the window, before anything else hears of it. With
            the search's list open, the first press beside it only closes it:
            nobody means to change the song with that
            @param gesture as Gtk.GestureMultiPress
            @param count as int
            @param x as float
            @param y as float
        """
        self.__go_by_keys(False)
        if not self.finds.is_shown:
            return
        (x, y) = self.translate_coordinates(self.__over, int(x), int(y))
        if self.finds.holds(self.__over, x, y):
            return
        self.finds.close()
        if y > self.__header.get_allocated_height():
            self.canvas.grab_focus()
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def __on_button_release(self, window, event):
        if event.button == 8:
            self.go_back()
            return True

    def __on_realize(self, window):
        """
            Give the window its place, then look for new music
        """
        try:
            self.__say_place()
            if App().settings.get_value("window-maximized"):
                self.maximize()
        except Exception as e:
            Logger.error("WallWindow::__on_realize(): %s", e)
        if App().settings.get_value("auto-update") or\
                App().tracks.is_empty():
            App().scanner.update(ScanType.FULL)
            if not self.canvas.tiles:
                # The empty wall was hung before the reading began
                self.reload()

    def __say_place(self):
        """
            Ask for the size and the place it had when it last was a window
            among others
        """
        (size, position) = self.__written()
        if size is not None:
            self.resize(size[0], size[1])
        if position is not None:
            self.move(position[0], position[1])

    def __written(self):
        """
            The size and the place that are written down, if they are a
            size and a place. The screen it stood on may be gone since, a
            second one unplugged or the laptop taken from its dock, and not
            every window manager minds: Xfce's lays a window that is called
            back where it is told, beside the screen. So a place where the
            window's upper edge couldn't be got hold of is no place: it goes
            to the screen that is nearest, all of it
            @return ([int, int]/None, [int, int]/None)
        """
        size = list(App().settings.get_value("window-size"))
        position = list(App().settings.get_value("window-position"))
        if len(size) != 2:
            return (None, None)
        if len(position) != 2:
            return (size, None)
        display = self.get_display()
        top = Gdk.Rectangle()
        (top.x, top.y, top.width, top.height) = (*position, size[0],
                                                 min(size[1], 80))
        for i in range(display.get_n_monitors()):
            (meets, common) = display.get_monitor(i).get_geometry()\
                .intersect(top)
            if meets and common.width >= 120 and common.height >= 40:
                return (size, position)
        screen = display.get_monitor_at_point(position[0] + size[0] // 2,
                                              position[1] + size[1] // 2)
        if screen is None:
            return (size, position)
        room = screen.get_workarea()
        size = [min(size[0], room.width), min(size[1], room.height)]
        return (size, [max(room.x, min(position[0],
                                       room.x + room.width - size[0])),
                       max(room.y, min(position[1],
                                       room.y + room.height - size[1]))])

    def __on_hide(self, window):
        """
            Closed, while the music goes on. Whoever calls it back wants to
            see it: also when he had put it away before he closed it
            @param window as Gtk.Window
        """
        self.__gone = App().settings.get_value("window-maximized").get_boolean()
        self.unfullscreen()
        self.unmaximize()
        self.deiconify()

    def __lay(self):
        """
            Lay the window where it was, by hand: GTK has asked for that
            place before and thinks nothing has changed
        """
        window = self.get_window()
        (size, position) = self.__written()
        if window is None or position is None or\
                "Wayland" in type(self.get_display()).__name__:
            return
        room = self.get_allocation()
        if not self.get_mapped():
            # Its parts laid out once, unseen: then they tell which shadow
            # GTK reckons with. In front it is larger than behind
            self.get_preferred_width()
            self.get_preferred_height()
            (room.x, room.y) = (0, 0)
            (room.width, room.height) = (size[0] + 100, size[1] + 100)
            self.queue_resize()
            self.size_allocate(room)
        (left, top) = self.__over.translate_coordinates(self, 0, 0)
        inside = self.__over.get_allocation()
        window.move_resize(position[0] - left, position[1] - top,
                           size[0] + room.width - inside.width,
                           size[1] + room.height - inside.height)

    def __on_there(self, window, event):
        """
            It is on the screen. A window manager may have given it another
            place, but one that is there it moves where it is asked to
        """
        if self.__gone is False:
            self.__lay()
        self.__gone = None

    def __on_configure(self, window, event):
        """
            Keep the window's size and place, once it stands still
        """
        def save():
            self.__save_id = None
            if self.get_visible() and not self.is_maximized() and\
                    not self.__is_full:
                App().settings.set_value("window-size", GLib.Variant(
                    "ai", list(self.get_size())))
                App().settings.set_value("window-position", GLib.Variant(
                    "ai", list(self.get_position())))

        if self.__save_id is not None:
            GLib.source_remove(self.__save_id)
        self.__save_id = GLib.timeout_add(400, save)

    def __on_window_state(self, window, event):
        state = event.new_window_state
        self.__is_full = bool(state & Gdk.WindowState.FULLSCREEN)
        # A window that is gone fills nothing, and it will again
        if not self.__is_full and self.get_visible():
            App().settings.set_boolean("window-maximized", bool(
                state & Gdk.WindowState.MAXIMIZED))
