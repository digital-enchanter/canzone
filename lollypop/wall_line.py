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

from gi.repository import Gdk, GLib, GObject, Gtk

from math import exp
from time import localtime, strftime, time

import cairo

from lollypop.define import App
from lollypop.logger import Logger
from lollypop.sqlcursor import SqlCursor
from lollypop.wall_theme import (
    LINE, TEXT, TEXT2, ease, ms, now, rgb, rounded, tone, wheel, write)

TALL = 58         # the songs
RULER = 22        # the minutes below them
EDGE = 40         # the arrows at both ends
AHEAD = 1200      # the width of the window is twenty minutes
JUMP_MS = 260
MOST = 60
SWIPE = 6         # a press that moves this far is a swipe, not a click
HOME = 20         # seconds alone before the line goes back to what plays


class Piece:
    """
        A song on the line
    """
    __slots__ = ("track", "row", "x", "seconds", "first", "at")

    def __init__(self, track, row, x, seconds, first, at=0):
        self.track = track
        self.row = row
        self.x = x
        self.seconds = seconds
        self.first = first
        self.at = at


class Line(Gtk.DrawingArea):
    """
        What played, what plays and everything that follows, drawn to scale.
        The song that plays starts at the left edge and a white mark travels
        through it. The arrows at both ends, a swipe or the wheel show more
    """
    __gsignals__ = {
        "pointed": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # A song from before: its place in the past
        "again": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # Other songs lie on it now
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, covers, library, past):
        """
            Init line
            @param covers as Covers
            @param library as Library
            @param past as Past
        """
        Gtk.DrawingArea.__init__(self)
        self.__covers = covers
        self.__library = library
        self.__past = past
        self.__pieces = []
        self.__before = []
        self.__keys = set()
        self.__end = ""
        # How far one looks away from what plays, in px: to the right of it,
        # or with a minus to what played before; and where that is going
        self.__look = 0
        self.__look_to = 0
        self.__left = 0
        self.__pointer = None
        self.__press = None
        self.__swiping = False
        self.__holding = False
        self.__speed = 0
        self.__arrow = 0
        self.__lit = 0
        self.__position = (0, 0)
        self.__shown = 0
        self.__jump = None
        self.__last_tick = 0
        self.__timeout_id = None
        self.__tick_id = None
        self.__rebuild_id = None
        self.__home_id = None
        self.source = ""
        self.set_size_request(-1, TALL + RULER)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK |
                        Gdk.EventMask.BUTTON_PRESS_MASK |
                        Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.SCROLL_MASK |
                        Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.connect("draw", self.__on_draw)
        self.connect("motion-notify-event", self.__on_motion)
        self.connect("leave-notify-event", self.__on_leave)
        self.connect("button-press-event", self.__on_press)
        self.connect("button-release-event", self.__on_release)
        self.connect("scroll-event", self.__on_scroll)
        self.__covers.connect("loaded", self.__on_loaded)
        player = App().player
        player.connect("current-changed", self.__on_current_changed)
        player.connect("seeked", self.__on_seeked)
        player.connect("status-changed", self.__on_status_changed)
        for signal in ("playback-setted", "playback-added",
                       "playback-updated", "playback-removed"):
            player.connect(signal, lambda *x: self.rebuild())

    def rebuild(self):
        """
            Read again what follows, once the player is done changing
        """
        if self.__rebuild_id is None:
            # Before the next picture is drawn: an idle moment may be long
            # in coming while something moves
            self.__rebuild_id = GLib.idle_add(
                self.__build, priority=GLib.PRIORITY_HIGH_IDLE)

    def light(self, album_id):
        """
            Mark the songs of a cover pointed at
            @param album_id as int
        """
        if album_id != self.__lit:
            self.__lit = album_id
            self.queue_draw()

    def look(self, windows):
        """
            Look further along the line, or go home with 0
            @param windows as float => how many windows wide, - for the past
        """
        self.__glide(self.__look_to + windows * self.__room * 0.8
                     if windows else 0)

    @property
    def pieces(self):
        """
            What plays and what follows
            @return [Piece]
        """
        return self.__pieces

    @property
    def before(self):
        """
            What played before, the newest last
            @return [Piece]
        """
        return self.__before

    @property
    def looks_away(self):
        """
            True if the line doesn't show what plays at its place
            @return bool
        """
        return abs(self.__look_to) > 1

    def where(self, index):
        """
            Where a song is on the line, for tests
            @param index as int => with a minus, a song from before
            @return (float, float) => left and width
        """
        piece = self.__before[index] if index < 0 else self.__pieces[index]
        scale = self.__scale
        return (EDGE + piece.x * scale - self.__pan(self.__shown) -
                self.__look, piece.seconds * scale)

    @property
    def mark(self):
        """
            Where the white mark is, for tests
            @return float
        """
        return EDGE + self.__shown * self.__scale - \
            self.__pan(self.__shown) - self.__look

#######################
# PRIVATE: PLACES     #
#######################
    @property
    def __room(self):
        """
            How wide the line is between its arrows
            @return float
        """
        return max(200, self.get_allocated_width() - 2 * EDGE)

    @property
    def __scale(self):
        """
            How wide a second is
            @return float
        """
        return max(200, self.get_allocated_width()) / AHEAD

    def __pan(self, seconds):
        """
            In a very long song the line moves on under the mark
            @param seconds as float
            @return float
        """
        return max(0, seconds * self.__scale - self.__room * 0.7)

    @property
    def __limits(self):
        """
            How far one can look back and ahead
            @return (float, float)
        """
        if not self.__pieces:
            return (0, 0)
        (scale, pan) = (self.__scale, self.__pan(self.__now_at()))
        first = self.__before[0].x if self.__before else 0
        last = self.__pieces[-1]
        return (min(0, first * scale - pan),
                max(0, (last.x + last.seconds) * scale - pan - self.__room))

    def __build(self):
        """
            Read what played, what plays and what follows
        """
        self.__rebuild_id = None
        player = App().player
        track = player.current_track
        (had, had_before) = (self.__pieces, self.__before)
        pieces = []
        before = []
        self.__end = ""
        if track.id is not None:
            try:
                SqlCursor.add(App().db)
                tracks = [(t, i == 0) for (i, t) in enumerate(
                    track.album.tracks)]
                ids = [t.id for (t, first) in tracks]
                at = ids.index(track.id) if track.id in ids else 0
                tracks = tracks[at:]
                albums = player.albums
                following = albums[albums.index(track.album) + 1:]\
                    if track.album in albums else []
                for album in following:
                    if len(tracks) >= MOST:
                        break
                    tracks += [(t, i == 0) for (i, t) in enumerate(
                        album.tracks)]
                else:
                    self.__end = "%s ends here" % self.source\
                        if self.source and following else\
                        "The music ends here"
                rows = {r.track_id: r for r in self.__library.rows_for_ids(
                    [t.id for (t, first) in tracks[:MOST] if t.id >= 0])}
                x = 0
                for (t, first) in tracks[:MOST]:
                    row = rows.get(t.id)
                    seconds = max(1, (row.duration if row is not None else
                                      t.duration) / 1000)
                    pieces.append(Piece(t, row, x, seconds, first))
                    x += seconds
                before = self.__build_before()
            except Exception as e:
                Logger.error("Line::__build(): %s", e)
            finally:
                SqlCursor.remove(App().db)
        # Another song plays: at first everything stays where it is, then
        # the line glides to it
        moved = self.__moved(had, had_before, pieces)
        self.__pieces = pieces
        self.__before = before
        self.__keys = {p.row.key for p in before + pieces
                       if p.row is not None}
        if moved:
            self.__look -= moved * self.__scale - self.__pan(self.__shown)
            self.__look_to = self.__look if self.__is_browsing() else 0
            self.__shown = 0
        self.__sync(not moved)
        self.__glide(self.__look_to)
        self.emit("changed")
        return False

    def __build_before(self):
        """
            Read what played before
            @return [Piece]
        """
        songs = self.__past.songs[-MOST:]
        first = len(self.__past.songs) - len(songs)
        rows = self.__library.rows_for_uris([uri for (uri, at) in songs])
        x = 0
        pieces = []
        for (i, (uri, at)) in reversed(list(enumerate(songs))):
            row = rows.get(uri)
            if row is None:
                continue
            seconds = max(1, row.duration / 1000)
            x -= seconds
            # Its place in the past is what a click asks for
            pieces.insert(0, Piece(first + i, row, x, seconds, True, at))
        return pieces

    def __moved(self, had, had_before, pieces):
        """
            How far away the song that plays now was on the line
            @param had as [Piece]
            @param had_before as [Piece]
            @param pieces as [Piece]
            @return float => seconds
        """
        if not had or not pieces or had[0].track.id == pieces[0].track.id:
            return 0
        for piece in had[1:]:
            if piece.track.id == pieces[0].track.id:
                return piece.x
        for piece in reversed(had_before):
            if piece.row.track_id == pieces[0].track.id:
                return piece.x
        return 0

    def __is_browsing(self):
        """
            True if someone is looking along the line right now
            @return bool
        """
        return self.__swiping or self.__home_id is not None or (
            self.__pointer is not None and abs(self.__look_to) > 1 and
            self.__press is None and not self.__chose)

    __chose = False
    __seen = None

#######################
# PRIVATE: MOVEMENT   #
#######################
    def __sync(self, jump=False):
        """
            Ask the player where it is
            @param jump as bool => glide there quickly
        """
        try:
            position = max(0, App().player.position / 1000)
        except Exception:
            position = 0
        if self.__pieces and position > self.__pieces[0].seconds + 2:
            position = 0
        self.__position = (position, now())
        if jump:
            self.__jump = (self.__shown, now())
        self.__move()

    def __now_at(self):
        """
            Where the mark should be, in seconds
            @return float
        """
        (position, since) = self.__position
        if App().player.is_playing:
            position += (now() - since) / 1000
        if self.__pieces:
            position = min(position, self.__pieces[0].seconds)
        return position

    def __glide(self, look):
        """
            Go and look somewhere else on the line
            @param look as float => px
        """
        (first, last) = self.__limits
        self.__look_to = max(first, min(last, look))
        self.__move()

    def __move(self):
        """
            Keep the mark moving
        """
        if self.__tick_id is None and (
                self.__jump or self.__arrow or
                abs(self.__look_to - self.__look) > 0.3):
            self.__last_tick = now()
            self.__tick_id = self.add_tick_callback(self.__on_tick)
        if App().player.is_playing and self.__timeout_id is None:
            self.__timeout_id = GLib.timeout_add(125, self.__on_timeout)
        self.queue_draw()

    def __on_tick(self, *ignore):
        """
            One picture of the movement
            @return bool
        """
        time = now()
        passed = min(100, time - self.__last_tick)
        self.__last_tick = time
        if self.__jump is not None and time - self.__jump[1] > JUMP_MS:
            self.__jump = None
        if self.__arrow and self.__press is not None and\
                time - self.__press[2] > 350:
            # An arrow held down keeps going
            (first, last) = self.__limits
            self.__look_to = max(first, min(
                last, self.__look_to + self.__arrow * passed * 1.4))
        left = self.__look_to - self.__look
        if abs(left) < 0.3:
            self.__look = self.__look_to
        else:
            self.__look += left * (1 - exp(-passed / 70))
        self.queue_draw()
        if self.__jump is None and not self.__arrow and\
                self.__look == self.__look_to:
            self.__tick_id = None
            return False
        return True

    def __on_timeout(self):
        if not App().player.is_playing:
            self.__timeout_id = None
            return False
        at = self.__now_at()
        seen = (int(at), int(at * self.__scale))
        if now() - self.__position[1] > 2000:
            self.__sync()
        elif self.get_mapped() and seen != self.__seen:
            self.queue_draw()
        self.__seen = seen
        return True

    def __go_home_later(self):
        """
            Left alone, the line goes back to what plays
        """
        def home():
            self.__home_id = None
            if self.__pointer is None and not self.__swiping:
                self.__glide(0)
            return False
        self.__stay()
        if self.looks_away:
            self.__home_id = GLib.timeout_add_seconds(HOME, home)

    def __stay(self):
        if self.__home_id is not None:
            GLib.source_remove(self.__home_id)
            self.__home_id = None

#######################
# PRIVATE: DRAWING    #
#######################
    def __on_draw(self, widget, cr):
        """
            Draw the line
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        width = self.get_allocated_width()
        cr.set_source_rgb(*rgb(LINE))
        cr.paint()
        if not self.__pieces:
            write(self, cr, "Click a cover: its songs lie down here in "
                  "order, and the covers after it line up behind them.",
                  28, TALL / 2, width - 56, 15, TEXT2)
            return
        time = now()
        at = self.__now_at()
        if self.__jump is not None:
            (start, since) = self.__jump
            at = start + (at - start) * ease((time - since) / JUMP_MS)
        self.__shown = at
        scale = self.__scale
        left = self.__left = EDGE - self.__pan(at) - self.__look
        for piece in reversed(self.__before):
            (x, w) = (left + piece.x * scale, piece.seconds * scale)
            if x + w < 0:
                break
            if x < width:
                self.__draw_piece(cr, piece, x, w, -1, at)
        for (i, piece) in enumerate(self.__pieces):
            (x, w) = (left + piece.x * scale, piece.seconds * scale)
            if x + w < 0:
                continue
            if x > width:
                break
            self.__draw_piece(cr, piece, x, w, i, at)
        last = self.__pieces[-1]
        x = left + (last.x + last.seconds) * scale
        if x < width and self.__end:
            write(self, cr, self.__end, x + 14, 20, width - x - 20, 14,
                  TEXT2)
        self.__draw_ruler(cr, left + at * scale, at, width)
        self.__draw_pointer(cr, width)
        self.__draw_arrows(cr, width)

    def __draw_piece(self, cr, piece, x, w, i, at):
        """
            Draw a song
            @param cr as cairo.Context
            @param piece as Piece
            @param x as float
            @param w as float
            @param i as int => 0 plays, -1 played before
            @param at as float => the mark, in seconds
        """
        row = piece.row
        cover = self.__covers.get(row.key) if row is not None else None
        color = cover.color if cover is not None else "#4a5568"
        wide = w - (3 if i < 0 or i + 1 < len(self.__pieces) and
                    self.__pieces[i + 1].first else 1)
        lit = 0.05 if row is not None and self.__lit and\
            row.album_id == self.__lit else 0
        cr.save()
        cr.rectangle(x, 0, max(1, wide), TALL)
        cr.clip()
        light = 0.27 if i == 0 else 0.135 if i < 0 else 0.21
        cr.set_source_rgb(*tone(color, light + lit, 0.36 if i >= 0
                                else 0.24))
        cr.paint()
        if i == 0:
            played = at * self.__scale
            cr.rectangle(x, 0, played, TALL)
            cr.set_source_rgb(*tone(color, 0.44, 0.4))
            cr.fill()
            cr.rectangle(x + played - 1, 0, 2, TALL)
            cr.set_source_rgb(1, 1, 1)
            cr.fill()
        inner = x + 9
        if cover is not None and wide > 120 and (piece.first or i == 0):
            size = cover.thumb_size
            cr.save()
            cr.translate(x + 7, 7)
            cr.scale(44 / size, 44 / size)
            cr.set_source_surface(cover.thumb, 0, 0)
            cr.paint_with_alpha(0.55 if i < 0 else 1)
            cr.restore()
            inner = x + 60
        if wide > 40:
            name = row.name if row is not None else piece.track.name
            under = (row.artists if row is not None else "")\
                if piece.first or i == 0 else ms(piece.seconds * 1000)
            room = x + wide - inner - 6
            write(self, cr, name, inner, 11, room, 14,
                  "#ffffff" if i == 0 else TEXT if i > 0 else "#b4b9c2",
                  i == 0)
            write(self, cr, under, inner, 31, room, 12.5,
                  "#f1f3f5" if i == 0 else "#c6cad1" if i > 0
                  else "#8f95a0")
        cr.restore()

    def __draw_ruler(self, cr, mark, at, width):
        """
            Draw the minutes from now on, and when the songs before played
            @param cr as cairo.Context
            @param mark as float
            @param at as float
            @param width as float
        """
        total = self.__pieces[-1].x + self.__pieces[-1].seconds
        minutes = 5
        while minutes * 60 < total + 600 and minutes <= 240:
            x = mark + minutes * 60 * self.__scale
            if x > width:
                break
            if x > 0:
                cr.rectangle(x, TALL, 1, RULER)
                cr.set_source_rgb(*rgb("#3a3f47"))
                cr.fill()
                write(self, cr, "in %d min" % minutes if minutes < 60 else
                      "in %d h %02d" % (minutes // 60, minutes % 60),
                      x + 6, TALL + 3, 90, 12, "#9298a2")
            minutes += 5
        for piece in reversed(self.__before):
            (x, w) = (self.__left + piece.x * self.__scale,
                      piece.seconds * self.__scale)
            if x + w < 0:
                break
            if x < width and w > 60:
                write(self, cr, clock(piece.at), x + 9, TALL + 3, w - 14, 12,
                      "#8a909b")
        if -2 < mark < width:
            label = "%s of %s" % (ms(at * 1000),
                                  ms(self.__pieces[0].seconds * 1000))
            cr.rectangle(mark, TALL, 96, RULER)
            cr.set_source_rgb(*rgb(LINE))
            cr.fill()
            cr.rectangle(mark - 1, TALL, 2, RULER)
            cr.set_source_rgb(1, 1, 1)
            cr.fill()
            write(self, cr, label, mark + 8, TALL + 3, 110, 12, "#ffffff")

    def __draw_pointer(self, cr, width):
        """
            Say what a click would do
            @param cr as cairo.Context
            @param width as float
        """
        if self.__pointer is None or self.__swiping or self.__spot(
                self.__pointer) is not None:
            return
        found = self.__under(self.__pointer)
        if found is None:
            return
        (piece, seconds) = found
        cr.rectangle(self.__pointer, 0, 1, TALL)
        cr.set_source_rgba(1, 1, 1, 0.75)
        cr.fill()
        if piece is self.__pieces[0]:
            label = "Go to %s" % ms(seconds * 1000)
        else:
            name = piece.row.name if piece.row is not None else\
                piece.track.name
            label = "Play \u201c%s\u201d%s, %s" % (
                name, " again" if piece.at else "",
                ms(piece.seconds * 1000))
        layout = self.create_pango_layout(label)
        wide = min(420, layout.get_pixel_size()[0] + 14)
        x = max(EDGE, min(self.__pointer + 6, width - wide - EDGE))
        cr.rectangle(x, TALL + 1, wide, RULER - 3)
        cr.set_source_rgb(*rgb("#e9ebee"))
        cr.fill()
        write(self, cr, label, x + 7, TALL + 3, wide - 12, 12, "#111111")

    def __draw_arrows(self, cr, width):
        """
            Draw the arrows where there is more to see, and the way home
            @param cr as cairo.Context
            @param width as float
        """
        spot = self.__spot(self.__pointer) if self.__pointer is not None\
            else None
        home = self.__home(width)
        for (side, x, more) in self.__sides(width):
            # Darker to the edge; under the way home it stays dark for longer
            wide = EDGE + 34 if home is None or (home[0] < width / 2) != (
                side < 0) else EDGE + 190
            pattern = cairo.LinearGradient(*(
                (0, 0, wide, 0) if side < 0 else
                (width, 0, width - wide, 0)))
            ground = rgb(LINE)
            pattern.add_color_stop_rgba(0, *ground, 0.96)
            pattern.add_color_stop_rgba(0.45 if wide < 100 else 0.66,
                                        *ground, 0.82)
            pattern.add_color_stop_rgba(1, *ground, 0)
            cr.rectangle(0 if side < 0 else width - wide, 0, wide, TALL)
            cr.set_source(pattern)
            cr.fill()
            if not more:
                continue
            hot = spot == side
            if hot:
                rounded(cr, x + 4, 11, EDGE - 8, TALL - 22, 6)
                cr.set_source_rgba(1, 1, 1, 0.13)
                cr.fill()
            cr.set_source_rgba(1, 1, 1, 1 if hot else 0.72)
            cr.set_line_width(2)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            middle = x + EDGE / 2
            cr.move_to(middle - side * 3.5, TALL / 2 - 7)
            cr.line_to(middle + side * 3.5, TALL / 2)
            cr.line_to(middle - side * 3.5, TALL / 2 + 7)
            cr.stroke()
        if home is not None:
            hot = spot == "home"
            (x, w) = home
            rounded(cr, x, 13, w, TALL - 26, (TALL - 26) / 2)
            cr.set_source_rgba(1, 1, 1, 1 if hot else 0.9)
            cr.fill()
            write(self, cr, "Back to now", x + 14, 21, w - 20, 13.5,
                  "#111111", True)

    def __sides(self, width):
        """
            The two ends of the line
            @param width as float
            @return [(int, float, bool)] => side, left, if there is more
        """
        (first, last) = self.__limits
        return [(-1, 0, self.__look > first + 2 or
                 self.__look_to > first + 2),
                (1, width - EDGE, self.__look < last - 2 or
                 self.__look_to < last - 2)]

    def __home(self, width):
        """
            Where the way back to what plays is, on its side
            @param width as float
            @return (float, float)/None
        """
        if abs(self.__look) < 60 or abs(self.__look_to) < 1:
            return None
        return (EDGE + 6, 112) if self.__look > 0 else\
            (width - EDGE - 118, 112)

#######################
# PRIVATE: THE MOUSE  #
#######################
    def __spot(self, x):
        """
            Which arrow is at a point, or the way home
            @param x as float
            @return int/str/None
        """
        width = self.get_allocated_width()
        home = self.__home(width)
        if home is not None and home[0] <= x < home[0] + home[1]:
            return "home"
        for (side, left, more) in self.__sides(width):
            if more and left <= x < left + EDGE:
                return side
        return None

    def __under(self, x):
        """
            Which song is at a point, and which second of it
            @param x as float
            @return (Piece, float)/None
        """
        if not self.__pieces:
            return None
        seconds = (x - self.__left) / self.__scale
        for piece in (self.__before if seconds < 0 else self.__pieces):
            if piece.x <= seconds < piece.x + piece.seconds:
                return (piece, seconds - piece.x)
        return None

    def __go(self, x):
        """
            Do what a click there asks for
            @param x as float
        """
        found = self.__under(x)
        if found is None:
            return
        (piece, seconds) = found
        self.__chose = True
        GLib.timeout_add(700, self.__forget_choice)
        if piece is self.__pieces[0]:
            App().player.seek(int(seconds * 1000))
        elif piece.at:
            self.emit("again", piece.track)
        else:
            App().player.load(piece.track)
        self.__stay()

    def __forget_choice(self):
        self.__chose = False
        return False

    def __on_motion(self, widget, event):
        self.__stay()
        self.__pointer = event.x if event.y < TALL + 4 or\
            self.__press is not None else None
        if self.__press is not None:
            (x, look, since, spot, on_now) = self.__press
            if spot is None and not self.__swiping and not self.__holding\
                    and abs(event.x - x) > SWIPE:
                self.__holding = on_now
                self.__swiping = not on_now
            if self.__swiping:
                (first, last) = self.__limits
                before = self.__look
                self.__look = self.__look_to = max(
                    first, min(last, look - (event.x - x)))
                self.__speed = self.__speed * 0.6 + (
                    self.__look - before) * 0.4
                self.__set_cursor("grabbing")
                self.queue_draw()
                return
        found = self.__under(event.x) if self.__pointer is not None else None
        spot = self.__spot(event.x) if self.__pointer is not None else None
        if self.__holding and found is not None and\
                found[0] is self.__pieces[0]:
            self.__position = (found[1], now())
        self.emit("pointed", found[0].row.album_id if found is not None and
                  spot is None and found[0].row is not None and
                  found[0].row.album else 0)
        self.__set_cursor("pointer" if found is not None or
                          spot is not None else None)
        self.queue_draw()

    def __set_cursor(self, name):
        window = self.get_window()
        if window is not None:
            window.set_cursor(Gdk.Cursor.new_from_name(
                self.get_display(), name) if name else None)

    def __on_leave(self, widget, event):
        self.__pointer = None
        self.emit("pointed", 0)
        self.__go_home_later()
        self.queue_draw()

    def __on_press(self, widget, event):
        if event.button != 1 or event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        spot = self.__spot(event.x) if event.y < TALL + 4 else None
        found = self.__under(event.x)
        on_now = found is not None and found[0] is self.__pieces[0] and\
            event.y < TALL
        self.__press = (event.x, self.__look, now(), spot, on_now)
        self.__swiping = self.__holding = False
        self.__speed = 0
        self.__look_to = self.__look if spot is None else self.__look_to
        if spot in (-1, 1):
            self.__arrow = spot
            self.look(spot)
        return True

    def __on_release(self, widget, event):
        if self.__press is None:
            return True
        (press, self.__press) = (self.__press, None)
        (swiped, self.__swiping) = (self.__swiping, False)
        self.__holding = False
        self.__arrow = 0
        if swiped:
            # What was swiped goes on a little by itself
            self.__glide(self.__look + self.__speed * 9)
            self.__set_cursor(None)
        elif press[3] == "home":
            self.__glide(0)
        elif press[3] is None:
            self.__go(event.x)
        return True

    def __on_scroll(self, widget, event):
        if not self.__pieces:
            return False
        self.__stay()
        (dx, dy, fingers) = wheel(event)
        self.__glide(self.__look_to + (dx if abs(dx) > abs(dy) else dy) *
                     120)
        return True

#######################
# PRIVATE: EVENTS     #
#######################
    def __on_current_changed(self, player):
        track = player.current_track
        self.__past.start(track.uri if track.id is not None else None)
        self.rebuild()

    def __on_seeked(self, player, position):
        """
            The player went to another place
            @param player as Player
            @param position as int (ms)
        """
        self.__position = (position / 1000, now())
        self.__jump = (self.__shown, now())
        self.__move()

    def __on_status_changed(self, player):
        self.__sync()

    def __on_loaded(self, covers, key):
        if key in self.__keys:
            self.queue_draw()


def clock(at):
    """
        When a song played, as one would say it
        @param at as int => seconds since 1970
        @return str
    """
    (then, today) = (localtime(at), localtime())
    if then[:3] == today[:3]:
        return strftime("%H:%M", then)
    if then[:3] == localtime(time() - 86400)[:3]:
        return strftime("yesterday %H:%M", then)
    if time() - at < 6 * 86400:
        return strftime("%A %H:%M", then)
    return "%d %s" % (then.tm_mday, strftime(
        "%b" if then.tm_year == today.tm_year else "%b %Y", then))
