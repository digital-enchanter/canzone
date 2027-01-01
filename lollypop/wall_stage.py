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

import cairo
from gi.repository import Gdk, GLib, GObject, Gtk

from os.path import getsize
from threading import Thread

from lollypop.define import App, ArtBehaviour
from lollypop.logger import Logger
from lollypop.objects_album import Album
from lollypop.wall_names import credits
from lollypop.wall_accent import MAKER, accent
from lollypop.wall_theme import (
    disc, ease, fitting, icon, now, rgb, write)

ROLL_MS = 420     # rolling down over the wall
BACK_MS = 280     # and up again
BARS_MS = 320     # the bars at the top coming and going
FADE_MS = 700     # from one song's picture to the next
REST = 3500       # ms without the mouse before only the picture is left
WORDS = 6000      # ms a new song's name stays
COVER = 0.76      # the picture's part of the height
CORNER = 0.30     # and when the artist has the stage


class Layer:
    """
        What one song puts on the stage, ready to be drawn
    """
    __slots__ = ("track_id", "ground", "ground_size", "cover", "cover_size",
                 "is_artist", "name", "artists", "since", "credit", "record")

    def __init__(self, track_id, name, artists, record=""):
        self.track_id = track_id
        self.name = name
        self.artists = artists
        # What its record is called: without a cover the colour goes by it
        self.record = record or name
        self.ground = self.cover = None
        self.ground_size = self.cover_size = (1, 1)
        self.is_artist = False
        self.since = 0
        self.credit = ""


class Stage(Gtk.DrawingArea):
    """
        Only the picture of the song that plays. It rolls down over the wall;
        left alone, the bars at the top go too. Behind it lies the same
        picture, blurred, or a photograph of the artist
    """
    __gsignals__ = {
        # It opened, closed, or changed what it covers
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "fullscreen": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, library, bars, side):
        """
            Init stage
            @param library as Library
            @param bars as callable => how high the bars at the top are
            @param side as callable => how wide the line at the side is
        """
        Gtk.DrawingArea.__init__(self)
        self.__library = library
        self.__bars = bars
        self.__side = side
        self.__is_open = False
        self.__rolled = (0, 0, 0)
        self.__top = (0, 0, 0)
        self.__layers = []
        self.__asked = 0
        self.__wanted = None
        self.__awake = 0
        self.__rest_id = None
        self.__tick_id = None
        self.__hover = None
        self.__spots = []
        self.__flash = 0
        self.__words_since = 0
        self.__placed = None
        self.__told = False
        self.set_no_show_all(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK |
                        Gdk.EventMask.BUTTON_PRESS_MASK |
                        Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.SCROLL_MASK)
        self.connect("draw", self.__on_draw)
        self.connect("motion-notify-event", self.__on_motion)
        self.connect("button-press-event", lambda *x: True)
        self.connect("button-release-event", self.__on_release)
        self.connect("scroll-event", lambda *x: True)
        self.connect("notify::scale-factor", lambda *x: self.show_playing())
        App().player.connect("current-changed",
                             lambda x: self.show_playing())
        App().player.connect("status-changed", lambda x: self.queue_draw())
        accent.connect("changed", lambda x: self.queue_draw())
        App().album_art.connect("album-artwork-changed",
                                lambda *x: self.show_playing(True))
        App().artist_art.connect("artist-artwork-changed",
                                 lambda *x: self.show_playing(True))

    def toggle(self, *ignore):
        """
            Roll down, or up again
        """
        (self.close if self.__is_open else self.open)()

    def open(self):
        """
            Roll down over the wall
        """
        if self.__is_open or App().player.current_track.id is None:
            return
        self.__is_open = True
        self.__told = False
        self.__rolled = (self.__value(self.__rolled, BACK_MS), 1, now())
        self.__top = (self.__bars(), self.__bars(), 0)
        self.__words_since = now()
        self.show()
        self.show_playing()
        self.wake()
        self.__start_ticking()
        self.emit("changed")

    def close(self):
        """
            Roll up again
        """
        if not self.__is_open:
            return
        self.__is_open = False
        self.__rolled = (self.__value(self.__rolled, ROLL_MS), 0, now())
        self.__set_top(self.__bars())
        self.__set_cursor(None)
        self.__start_ticking()
        self.emit("changed")

    def wake(self):
        """
            The mouse moved: the bars come back for a while
        """
        if not self.__is_open:
            return
        self.__awake = now()
        self.__set_top(self.__bars())
        self.__set_cursor("pointer" if self.__hover else None)
        if self.__rest_id is None:
            self.__rest_id = GLib.timeout_add(250, self.__on_rest)

    def set_ground(self, kind):
        """
            Choose what lies behind the picture
            @param kind as str => "cover" or "artist"
        """
        App().settings.set_value("stage-ground", GLib.Variant("s", kind))
        self.show_playing(True)

    def show_playing(self, again=False):
        """
            Bring the song that plays onto the stage
            @param again as bool => even if it is there already
        """
        track = App().player.current_track
        if not self.__is_open:
            return
        if track.id is None:
            self.close()
            return
        (w, h) = self.__window_size()
        wanted = (track.id, w, h, self.get_scale_factor())
        if wanted == self.__wanted and not again:
            return
        self.__wanted = wanted
        self.__asked += 1
        rows = self.__library.rows_for_ids([track.id] if track.id >= 0
                                           else [])
        row = rows[0] if rows else None
        layer = Layer(track.id, row.name if row else track.name,
                      row.artists if row else ", ".join(track.artists),
                      row.record if row else "")
        album_id = row.album_id if row is not None and row.album else 0
        Thread(target=self.__make, args=(
            self.__asked, layer, album_id if row else track.album_id,
            track.uri, list(track.artists), wanted,
            App().settings.get_value("stage-ground").get_string()),
            daemon=True).start()

    def place(self, over):
        """
            Which part of the window the stage covers
            @param over as Gtk.Widget
            @return (int, int, int, int)
        """
        (w, h) = (over.get_allocated_width(), over.get_allocated_height())
        top = self.__value(self.__top, BARS_MS)
        rolled = self.__value(self.__rolled, ROLL_MS if self.__is_open
                              else BACK_MS)
        return (0, round(top), max(1, w - self.__aside(top)),
                max(1, round((h - top) * rolled)))

    @property
    def is_open(self):
        """
            True if it is down, or on its way there
            @return bool
        """
        return self.__is_open

    @property
    def covers_all(self):
        """
            True if nothing of the wall can be seen
            @return bool
        """
        return self.__is_open and self.__value(self.__rolled, ROLL_MS) >= 1

    @property
    def layers(self):
        """
            What is on the stage, for tests
            @return [Layer]
        """
        return self.__layers

    def __aside(self, top):
        """
            What stands at the side comes and goes with the bars at the top
            @param top as float => how much of the bars can be seen
            @return int => so much of it at the right
        """
        return round(self.__side() * min(1, top / max(1, *self.__top[:2])))

#######################
# PRIVATE: PICTURES   #
#######################
    def __window_size(self):
        window = self.get_toplevel()
        return (window.get_allocated_width(), window.get_allocated_height())

    def __make(self, number, layer, album_id, uri, artists, wanted, kind):
        """
            Load and prepare the pictures, beside the window's own work
            @param number as int => only the newest is shown
            @param layer as Layer
            @param album_id as int => 0 for a song without an album
            @param uri as str
            @param artists as [str]
            @param wanted as (int, int, int, int)
            @param kind as str
        """
        from lollypop.wall_pictures import (
            blurred, filled, from_pixbuf, to_pixbuf)
        (track_id, w, h, scale) = wanted
        cover = ground = None
        asked = False
        try:
            side = min(1800, int(h * COVER * scale))
            if album_id:
                cover = App().album_art.get(
                    Album(album_id), side, side, 1,
                    ArtBehaviour.CROP_SQUARE | ArtBehaviour.NO_CACHE)
            if cover is None and uri.startswith("file:"):
                cover = App().album_art.get_from_song(uri, side)
            if kind == "artist":
                for artist in artists:
                    path = App().artist_art.get_path(artist)
                    if path is None:
                        continue
                    asked = True
                    # An empty file: nobody has a photograph
                    if getsize(path) > 100:
                        picture = filled(path, w, h, scale)
                        if picture is not None:
                            ground = to_pixbuf(picture)
                            layer.is_artist = True
                            layer.credit = credits.get(artist, "")
                            break
            if ground is None and cover is not None:
                ground = to_pixbuf(blurred(from_pixbuf(cover), w, h))
        except Exception as e:
            Logger.warning("Stage::__make(): %s: %s", uri, e)
        GLib.idle_add(self.__deliver, number, layer, cover, ground, scale)
        if kind == "artist" and not asked and artists and\
                App().settings.get_value("network-access"):
            # None yet: look for one, it comes in when it is found
            App().artist_art.download(artists[0], True)

    def __deliver(self, number, layer, cover, ground, scale):
        """
            Put a song's pictures on the stage
            @param number as int
            @param layer as Layer
            @param cover as GdkPixbuf.Pixbuf/None
            @param ground as GdkPixbuf.Pixbuf/None
            @param scale as int
        """
        if number != self.__asked or not self.__is_open:
            return
        if cover is not None:
            (layer.cover, layer.cover_size) = self.__surface(cover)
        if ground is not None:
            (layer.ground, layer.ground_size) = self.__surface(ground)
        same = self.__layers and self.__layers[-1].track_id == layer.track_id
        layer.since = now() if self.__layers else now() - FADE_MS
        self.__layers = self.__layers[-1:] + [layer]
        if not same:
            self.__words_since = now()
        self.__start_ticking()
        return False

    def __surface(self, pixbuf):
        """
            Put a picture where the screen can draw it fastest
            @param pixbuf as GdkPixbuf.Pixbuf
            @return (cairo.Surface, (int, int))
        """
        (w, h) = (pixbuf.get_width(), pixbuf.get_height())
        image = Gdk.cairo_surface_create_from_pixbuf(pixbuf, 1, None)
        window = self.get_window()
        if window is None:
            return (image, (w, h))
        scale = window.get_scale_factor()
        surface = window.create_similar_surface(
            cairo.CONTENT_COLOR, -(-w // scale), -(-h // scale))
        surface.set_device_scale(1, 1)
        cr = cairo.Context(surface)
        cr.set_source_surface(image, 0, 0)
        cr.paint()
        return (surface, (w, h))

#######################
# PRIVATE: MOVEMENT   #
#######################
    def __value(self, movement, long):
        """
            Where something is on its way
            @param movement as (float, float, float) => from, to, since
            @param long as float (ms)
            @return float
        """
        (start, end, since) = movement
        return start + (end - start) * ease((now() - since) / long)

    def __set_top(self, top):
        """
            Uncover the bars at the top, or cover them
            @param top as float
        """
        if self.__top[1] != top:
            self.__top = (self.__value(self.__top, BARS_MS), top, now())
            self.__start_ticking()

    def __on_rest(self):
        """
            Nobody moves the mouse: only the picture stays
        """
        if not self.__is_open:
            self.__rest_id = None
            return False
        window = self.get_toplevel()
        if now() - self.__awake < REST or window.search_entry.has_focus() and\
                window.finds.is_shown:
            return True
        self.__rest_id = None
        self.__set_top(0)
        self.__set_cursor("none")
        self.__start_ticking()
        return False

    def __set_cursor(self, name):
        window = self.get_window()
        if window is not None:
            window.set_cursor(Gdk.Cursor.new_from_name(
                self.get_display(), name) if name else None)

    def __start_ticking(self):
        if self.__tick_id is None:
            self.__tick_id = self.add_tick_callback(self.__on_tick)
        self.queue_draw()

    def __on_tick(self, *ignore):
        """
            One picture of the movement
            @return bool
        """
        time = now()
        moves = time - self.__rolled[2] < (ROLL_MS if self.__is_open
                                           else BACK_MS) + 40
        slides = time - self.__top[2] < BARS_MS + 40
        place = self.place(self.get_parent())
        if place != self.__placed:
            # The overlay gives the stage its place: ask it again, until the
            # last step was made however slowly the pictures come
            self.__placed = place
            self.get_parent().queue_allocate()
            moves = True
        self.queue_draw()
        if not self.__is_open and not moves:
            self.hide()
            self.__layers = []
            self.__wanted = None
            self.__tick_id = None
            self.emit("changed")
            return False
        fades = self.__layers and time - self.__layers[-1].since < FADE_MS
        if self.covers_all and not self.__told:
            self.__told = True
            self.emit("changed")
        speaks = time - max(self.__awake, self.__words_since) < WORDS + 700
        if moves or slides or fades or time - self.__flash < 600:
            return True
        self.__tick_id = None
        if speaks:
            # Only the words fade: no need to follow every picture
            GLib.timeout_add(50, self.__on_words)
        return False

    def __on_words(self):
        self.queue_draw()
        return self.get_visible() and self.__tick_id is None and\
            now() - max(self.__awake, self.__words_since) < WORDS + 700

#######################
# PRIVATE: DRAWING    #
#######################
    def __on_draw(self, widget, cr):
        """
            Draw the stage
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        (w, h) = self.__window_size()
        top = self.__value(self.__top, BARS_MS)
        rolled = self.__value(self.__rolled, ROLL_MS if self.__is_open
                              else BACK_MS)
        cr.set_source_rgb(*rgb("#0b0c0e"))
        cr.paint()
        # Everything counts from the window's corner, so that the ground
        # stands still while the bars come and go
        cr.translate(0, -top - (1 - rolled) * 90)
        self.__spots = []
        time = now()
        for (i, layer) in enumerate(self.__layers):
            alpha = ease((time - layer.since) / FADE_MS)
            if i + 1 < len(self.__layers) and ease(
                    (time - self.__layers[i + 1].since) / FADE_MS) >= 1:
                continue
            self.__draw_layer(cr, layer, w, h, top, alpha)
        shade = max(0, 1 - max(0, time - self.__awake - REST) / 400)
        if self.__layers:
            speaks = max(0, min(1, (WORDS + 600 - (time - max(
                self.__words_since, self.__awake))) / 600))
            self.__draw_words(cr, self.__layers[-1], w, h, top, speaks)
        self.__draw_buttons(cr, w - self.__aside(top), h, shade)
        self.__draw_flash(cr, w, h, top, time)

    def __cover_box(self, layer, w, h, top):
        """
            Where a song's picture stands
            @param layer as Layer
            @param w as float
            @param h as float
            @param top as float
            @return (float, float, float) => left, top, side
        """
        if layer.is_artist:
            side = h * CORNER
            return (h * 0.07, h - side - h * 0.08, side)
        room = h - top
        side = min(w * 0.62, room * COVER)
        return ((w - side) / 2, top + (room - side) * 0.42, side)

    def __draw_layer(self, cr, layer, w, h, top, alpha):
        """
            Draw a song's ground and picture
            @param cr as cairo.Context
            @param layer as Layer
            @param w as float
            @param h as float
            @param top as float
            @param alpha as float
        """
        if layer.ground is not None:
            (gw, gh) = layer.ground_size
            scale = max(w / gw, h / gh)
            cr.save()
            cr.translate((w - gw * scale) / 2, (h - gh * scale) / 2)
            cr.scale(scale, scale)
            cr.set_source_surface(layer.ground, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_BILINEAR)
            cr.paint_with_alpha(alpha)
            cr.restore()
        else:
            # No picture to glow: dark, or the record's own shade
            cr.set_source_rgba(*(rgb("#15171a") if layer.cover is not None
                                 else accent.shade(layer.record, 0.2, 0.45,
                                                   "#15171a", ())), alpha)
            cr.paint()
        self.__draw_shade(cr, layer, w, h, alpha)
        (x, y, side) = self.__cover_box(layer, w, h, top)
        # The light comes from above: the shadow falls below the picture
        shadow = soft_square()
        cr.save()
        cr.translate(x - side / 4, y - side / 4 + side * 0.028)
        cr.scale(side / 200, side / 200)
        cr.set_source_rgba(0, 0, 0, 0.7 * alpha)
        cr.mask_surface(shadow, 0, 0)
        cr.restore()
        if layer.cover is not None:
            cr.save()
            cr.rectangle(x, y, side, side)
            cr.clip()
            cr.translate(x, y)
            cr.scale(side / layer.cover_size[0], side / layer.cover_size[1])
            cr.set_source_surface(layer.cover, 0, 0)
            cr.get_source().set_filter(
                cairo.FILTER_GOOD if self.__tick_id is None
                else cairo.FILTER_BILINEAR)
            cr.paint_with_alpha(alpha)
            cr.restore()
        else:
            cr.rectangle(x, y, side, side)
            cr.set_source_rgba(*accent.tile(layer.record, "#1d2025"), alpha)
            cr.fill()
            # On a colour the name is the cover, as large as on the wall,
            # or as large as it is whole
            big = small = max(18, side * 0.07)
            if accent.is_chosen:
                big = side / 8
                small = fitting(self, layer.name, side * 0.84, big, small, 4)
            (tw, th) = write(self, cr, layer.name, x + side * 0.08,
                             y + side * 0.08, side * 0.84, small, "#eef0f3",
                             True, alpha, lines=4)
            write(self, cr, layer.artists, x + side * 0.08,
                  y + side * 0.1 + th, side * 0.84, big * 0.6,
                  MAKER if accent.is_chosen else "#a9aeb7",
                  False, alpha, lines=2)

    def __draw_shade(self, cr, layer, w, h, alpha):
        """
            Darken the ground, so that the picture is the brightest thing
            @param cr as cairo.Context
            @param layer as Layer
            @param w as float
            @param h as float
            @param alpha as float
        """
        if layer.is_artist:
            shade = cairo.LinearGradient(0, h * 0.35, 0, h)
            shade.add_color_stop_rgba(0, 0, 0, 0, 0.12 * alpha)
            shade.add_color_stop_rgba(1, 0, 0, 0, 0.82 * alpha)
            cr.set_source(shade)
            cr.paint()
            return
        shade = cairo.RadialGradient(w / 2, h * 0.42, h * 0.2,
                                     w / 2, h * 0.5, w * 0.72)
        shade.add_color_stop_rgba(0, 0, 0, 0, 0.16 * alpha)
        shade.add_color_stop_rgba(1, 0, 0, 0, 0.62 * alpha)
        cr.set_source(shade)
        cr.paint()

    def __draw_words(self, cr, layer, w, h, top, alpha):
        """
            Say what plays: when it starts, and when the mouse moves
            @param cr as cairo.Context
            @param layer as Layer
            @param w as float
            @param h as float
            @param top as float
            @param alpha as float
        """
        if layer.is_artist:
            # The name belongs to this look, it stays
            (x, y, side) = self.__cover_box(layer, w, h, top)
            left = x + side + h * 0.035
            (tw, th) = write(self, cr, layer.name, left, y + side - h * 0.105,
                             w * 0.6, h * 0.042, "#ffffff", True)
            write(self, cr, layer.artists, left, y + side - h * 0.038,
                  w * 0.6, h * 0.022, "#d9dce1")
            if layer.credit:
                # Who took it: the photographs are free, and this is the price
                write(self, cr, "Photograph: " + layer.credit, x, h - 26,
                      w * 0.6, 11.5, "#aeb3bc")
            return
        if alpha <= 0 or layer.cover is None:
            return
        (x, y, side) = self.__cover_box(layer, w, h, top)
        (big, small) = (max(17, h * 0.021), max(13, h * 0.0145))
        room = h - y - side - big * 1.65 - small * 1.5
        y += side + max(6, room * 0.42)
        for (text, size, color, bold) in (
                (layer.name, big, "#ffffff", True),
                (layer.artists, small, "#d0d4da", False)):
            self.__centred(cr, text, w, y, size, color, bold, alpha)
            y += size * 1.65

    def __centred(self, cr, text, w, y, size, color, bold, alpha):
        """
            Write a line in the middle
            @param cr as cairo.Context
            @param text as str
            @param w as float
            @param y as float
            @param size as float
            @param color as str
            @param bold as bool
            @param alpha as float
        """
        from gi.repository import Pango, PangoCairo
        layout = self.create_pango_layout(text)
        font = self.get_pango_context().get_font_description().copy()
        font.set_absolute_size(size * Pango.SCALE)
        font.set_weight(Pango.Weight.MEDIUM if bold else Pango.Weight.NORMAL)
        layout.set_font_description(font)
        layout.set_width(int(w * 0.7 * Pango.SCALE))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_alignment(Pango.Alignment.CENTER)
        cr.set_source_rgba(*rgb(color), alpha)
        cr.move_to(w * 0.15, y)
        PangoCairo.show_layout(cr, layout)

    def __draw_buttons(self, cr, w, h, alpha):
        """
            Two small buttons in the corner, while the mouse is awake
            @param cr as cairo.Context
            @param w as float
            @param h as float
            @param alpha as float
        """
        artist = App().settings.get_value("stage-ground").get_string() ==\
            "artist"
        names = [("full", "fullscreen", "Fill the screen"),
                 ("ground", "blur" if artist else "artists",
                  "Show the cover" if artist else "Show the artist")]
        for (i, (name, picture, tip)) in enumerate(names):
            (x, y) = (w - 46 - 54 * i, h - 46)
            self.__spots.append((x - 24, y - 24, 48, 48, name))
            if alpha <= 0:
                continue
            hot = self.__hover == name
            disc(cr, x, y, 22, alpha * (1 if hot else 0.7))
            surface = icon(picture, 22, "#ffffff", self.get_scale_factor(),
                           self.get_window())
            cr.set_source_surface(surface, x - 11, y - 11)
            cr.paint_with_alpha(alpha * (1 if hot else 0.8))
            if hot:
                write(self, cr, tip, w - 150 - 54 * len(names), y - 9, 130,
                      13, "#ffffff", False, alpha, right=True)

    def __draw_flash(self, cr, w, h, top, time):
        """
            After a click on the picture: did it stop or go on?
            @param cr as cairo.Context
            @param w as float
            @param h as float
            @param top as float
            @param time as float
        """
        passed = time - self.__flash
        stopped = not App().player.is_playing
        if not self.__layers or passed > 600 and not stopped:
            return
        alpha = 1 if stopped else 1 - passed / 600
        (x, y, side) = self.__cover_box(self.__layers[-1], w, h, top)
        (cx, cy) = (x + side / 2, y + side / 2)
        disc(cr, cx, cy, 44, 0.9 * alpha)
        cr.set_source_rgba(1, 1, 1, alpha)
        if stopped:
            for d in (-11, 4):
                cr.rectangle(cx + d, cy - 16, 7, 32)
                cr.fill()
        else:
            cr.move_to(cx - 10, cy - 17)
            cr.line_to(cx + 20, cy)
            cr.line_to(cx - 10, cy + 17)
            cr.close_path()
            cr.fill()

#######################
# PRIVATE: THE MOUSE  #
#######################
    def __find(self, x, y):
        """
            What is under a point
            @param x as float
            @param y as float
            @return str/None
        """
        (w, h) = self.__window_size()
        top = self.__value(self.__top, BARS_MS)
        y += top
        for (sx, sy, sw, sh, name) in self.__spots:
            if sx <= x < sx + sw and sy <= y < sy + sh:
                return name
        if self.__layers:
            (cx, cy, side) = self.__cover_box(self.__layers[-1], w, h, top)
            if cx <= x < cx + side and cy <= y < cy + side:
                return "cover"
        return None

    def __on_motion(self, widget, event):
        hover = self.__find(event.x, event.y)
        if hover != self.__hover:
            self.__hover = hover
            self.__set_cursor("pointer" if hover else None)
            self.queue_draw()
        return False

    def __on_release(self, widget, event):
        found = self.__find(event.x, event.y)
        if event.button != 1:
            return True
        if found is None:
            # Beside the cover is the way out
            self.close()
        elif found == "cover":
            self.__flash = now()
            App().player.play_pause()
            self.__start_ticking()
        elif found == "full":
            self.emit("fullscreen")
        else:
            self.set_ground("cover" if App().settings.get_value(
                "stage-ground").get_string() == "artist" else "artist")
        return True


def soft_square():
    """
        A square of 200 with soft edges, on 300: the shadow of a picture
        @return cairo.Surface
    """
    if soft_square.kept is None:
        from PIL import Image, ImageFilter
        image = Image.new("L", (300, 300), 0)
        image.paste(255, (50, 50, 250, 250))
        image = image.filter(ImageFilter.GaussianBlur(11))
        soft_square.kept = cairo.ImageSurface.create_for_data(
            bytearray(image.tobytes()), cairo.FORMAT_A8, 300, 300, 300)
    return soft_square.kept


soft_square.kept = None
