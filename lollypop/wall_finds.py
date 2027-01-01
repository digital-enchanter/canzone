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

from re import finditer

from lollypop.define import App
from lollypop.search_index import plain
from lollypop.wall_accent import accent
from lollypop.wall_theme import (
    TEXT, TEXT2, ease, ms, now, rgb, rounded, wheel, write)

ROW = 34          # a song
PICTURE = 60      # an artist or an album
GROUP = 32        # the word above them
SIDE = 14         # the room inside the edge
FOOT = 38
SHADE = 30        # the shadow around it
SONGS = 0.58      # the songs' part of the width
LEAST = (560, 300)
ARTISTS = 4
ALBUMS = 40
SHOW_MS = 130


def marked(text, words):
    """
        Text with the typed beginnings of its words in bold
        @param text as str
        @param words as [str]
        @return str => markup
    """
    def bold(match):
        word = match.group(0)
        for typed in words:
            # As many letters as were typed, accents or not
            for i in range(1, len(word) + 1):
                if plain(word[:i]).strip() == typed:
                    return "<b>%s</b>%s" % (
                        GLib.markup_escape_text(word[:i]),
                        GLib.markup_escape_text(word[i:]))
        return GLib.markup_escape_text(word)
    (result, at) = ("", 0)
    for match in finditer(r"[^\W_]+", text or ""):
        result += GLib.markup_escape_text(text[at:match.start()])
        result += bold(match)
        at = match.end()
    return result + GLib.markup_escape_text((text or "")[at:])


class Finds(Gtk.DrawingArea):
    """
        What a search finds, shown while typing. It keeps its size whatever
        is typed, so that nothing jumps under the eye; its lower edge and its
        right edge can be drawn to another size, which it then keeps
    """
    __gsignals__ = {
        "artist": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "album": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "song": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "all": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, entry, library, covers):
        """
            Init suggestions
            @param entry as Gtk.SearchEntry
            @param library as Library
            @param covers as Covers
        """
        Gtk.DrawingArea.__init__(self)
        self.__entry = entry
        self.__library = library
        self.__covers = covers
        self.__columns = ([], [])
        self.__tall = [0, 0]
        self.__scroll = [0, 0]
        self.__lines = []
        self.__at = -1
        self.__hover = None
        self.__words = []
        self.__typed = ""
        self.__since = 0
        self.__pressed = None
        self.__drawn_to = None
        self.album_ids = []
        self.track_ids = []
        (self.__wide, self.__high) = App().settings.get_value("finds-size")
        self.set_no_show_all(True)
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
        entry.connect("changed", self.__on_changed)
        entry.connect("activate", self.__on_activate)
        entry.connect("key-press-event", self.__on_key_press)
        entry.connect("focus-out-event", lambda *x: self.close())
        entry.connect("focus-in-event", self.__on_asked)
        entry.connect("button-press-event", self.__on_asked)
        covers.connect("loaded", self.__on_loaded)
        accent.connect("changed", lambda x: self.queue_draw())

    def close(self):
        """
            Put the suggestions away
        """
        self.__at = -1
        self.hide()

    def place(self, over):
        """
            Where the list lies: under the search, as wide and as high as it
            was drawn, but never out of the window
            @param over as Gtk.Widget
            @return (int, int, int, int)
        """
        (x, y) = self.__entry.translate_coordinates(over, 0, 0) or (0, 0)
        y += self.__entry.get_allocated_height() + 8
        room = over.get_allocated_width()
        wide = max(LEAST[0], min(self.__wide, room - x - 12))
        # In a narrow window it moves to the left rather than out of sight
        x = max(12, min(x, room - wide - 12))
        high = min(self.__high, over.get_allocated_height() - y - 12)
        return (x - SHADE, y - SHADE, wide + 2 * SHADE,
                max(120, high) + 2 * SHADE)

    def holds(self, over, x, y):
        """
            True if a point belongs to the list or to the search
            @param over as Gtk.Widget
            @param x as float
            @param y as float
            @return bool
        """
        (left, top, wide, high) = self.place(over)
        if left + SHADE <= x < left + wide - SHADE and\
                top + SHADE <= y < top + high - SHADE:
            return True
        (ex, ey) = self.__entry.translate_coordinates(over, 0, 0) or (0, 0)
        return ex <= x < ex + self.__entry.get_allocated_width() and\
            ey <= y < ey + self.__entry.get_allocated_height()

    @property
    def lines(self):
        """
            What is suggested: (kind, value) for each line
            @return [(str, object)]
        """
        return [line[:2] for line in self.__lines]

    @property
    def is_shown(self):
        """
            True if suggestions are shown
            @return bool
        """
        return self.get_visible()

#######################
# PRIVATE: SEARCHING  #
#######################
    def __on_changed(self, entry):
        """
            Search again: the library answers in a few thousandths of a
            second, so at every letter
            @param entry as Gtk.SearchEntry
        """
        typed = entry.get_text().strip()
        if not typed or not entry.has_focus():
            self.close()
            return
        (artists, album_ids, track_ids, name) = self.__library.search(typed)
        self.album_ids = album_ids
        self.track_ids = track_ids
        self.__typed = typed
        self.__words = plain(name or typed).split()
        rows = self.__library.rows_for_ids(track_ids)
        songs = [("group", "Showing %s" % name if name else "Songs", GROUP)]
        songs += [("song", row, ROW) for row in rows]
        if not rows:
            songs.append(("none", "No song by that name", ROW))
        others = []
        if artists:
            others.append(("group", "Artists", GROUP))
            others += [("artist", (a, self.__library.count_for_artist(a)),
                        PICTURE) for a in artists[:ARTISTS]]
        tiles = self.__library.tiles_for_albums(album_ids[:ALBUMS])
        if tiles:
            others.append(("group", "Albums", GROUP))
            others += [("album", tile, PICTURE) for tile in tiles]
        if not others:
            others = [("group", "Artists and albums", GROUP),
                      ("none", "None by that name", ROW)]
        self.__columns = (songs, others)
        self.__tall = [sum(item[2] for item in column)
                       for column in self.__columns]
        self.__scroll = [0, 0]
        self.__at = -1
        self.__hover = None
        self.__lines = [("song", row.track_id, 0, i + 1)
                        for (i, row) in enumerate(rows)]
        for (i, (kind, value, high)) in enumerate(others):
            if kind == "artist":
                self.__lines.append((kind, value[0], 1, i))
            elif kind == "album":
                self.__lines.append((kind, value.album_id, 1, i))
        if rows:
            self.__lines.append(("all", typed, None, 0))
        if not self.get_visible():
            self.__since = now()
            self.show()
            self.add_tick_callback(self.__on_tick)
        self.queue_draw()

    def __on_tick(self, *ignore):
        self.queue_draw()
        return now() - self.__since < SHOW_MS

    def __on_asked(self, entry, event):
        """
            One went back to what is typed already
            @param entry as Gtk.Entry
            @param event as Gdk.Event
        """
        def again():
            if not self.get_visible():
                self.__on_changed(entry)
            return False
        if entry.get_text().strip():
            GLib.idle_add(again)
        return False

    def __choose(self, kind, value):
        """
            Do what a line stands for
            @param kind as str
            @param value as object
        """
        self.close()
        self.__entry.get_toplevel().canvas.grab_focus()
        self.emit(kind, value)

    def __on_activate(self, entry):
        typed = entry.get_text().strip()
        if 0 <= self.__at < len(self.__lines) and self.get_visible():
            self.__choose(*self.__lines[self.__at][:2])
        elif typed:
            self.__choose("all", typed)

    def __on_key_press(self, entry, event):
        """
            Arrows choose a line, Escape leaves
            @param entry as Gtk.Entry
            @param event as Gdk.EventKey
        """
        key = event.keyval
        if key == Gdk.KEY_Escape:
            self.close()
            entry.get_toplevel().canvas.grab_focus()
            return True
        if not self.get_visible() or not self.__lines:
            return False
        if key in (Gdk.KEY_Down, Gdk.KEY_Up):
            step = 1 if key == Gdk.KEY_Down else -1
            self.__select((self.__at + step) % len(self.__lines)
                          if self.__at >= 0 or step == 1
                          else len(self.__lines) - 1)
            return True
        if key in (Gdk.KEY_Left, Gdk.KEY_Right) and self.__at >= 0:
            # From a song to the artists and albums beside it, and back
            side = 1 if key == Gdk.KEY_Right else 0
            for (i, line) in enumerate(self.__lines):
                if line[2] == side:
                    if self.__lines[self.__at][2] != side:
                        self.__select(i)
                    return True
        return False

    def __select(self, at):
        """
            Mark a line, and bring it in sight
            @param at as int
        """
        self.__at = at
        (kind, value, side, i) = self.__lines[at]
        if side is not None:
            column = self.__columns[side]
            top = sum(item[2] for item in column[:i])
            room = self.__room
            if top - GROUP < self.__scroll[side]:
                self.__scroll[side] = max(0, top - GROUP)
            elif top + column[i][2] > self.__scroll[side] + room:
                self.__scroll[side] = top + column[i][2] - room
        self.queue_draw()

#######################
# PRIVATE: DRAWING    #
#######################
    @property
    def __size(self):
        """
            How large the list is drawn, without its shadow
            @return (float, float)
        """
        return (self.get_allocated_width() - 2 * SHADE,
                self.get_allocated_height() - 2 * SHADE)

    @property
    def __room(self):
        """
            How high the columns are
            @return float
        """
        return self.__size[1] - SIDE - FOOT

    def __sides(self):
        """
            Where the two columns are
            @return [(float, float)] => left and width
        """
        wide = self.__size[0] - 2 * SIDE
        first = int(wide * SONGS)
        return [(SHADE + SIDE, first - 12), (SHADE + SIDE + first + 12,
                                             wide - first - 12)]

    def __on_draw(self, widget, cr):
        """
            Draw the list
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        (w, h) = self.__size
        (x, y) = (SHADE, SHADE)
        t = ease((now() - self.__since) / SHOW_MS)
        if t < 1:
            cr.push_group()
            cr.translate(0, -6 * (1 - t))
        for i in range(SHADE - 6):
            rounded(cr, x - i, y - i + 6, w + 2 * i, h + 2 * i, 10 + i)
            cr.set_source_rgba(0, 0, 0, 0.3 * (1 - i / (SHADE - 6)) ** 2)
            cr.set_line_width(2)
            cr.stroke()
        rounded(cr, x, y, w, h, 10)
        cr.set_source_rgb(*rgb("#1d2025"))
        cr.fill()
        for (side, (left, wide)) in enumerate(self.__sides()):
            self.__draw_column(cr, side, left, wide)
        self.__draw_foot(cr, x, y + h - FOOT, w)
        if t < 1:
            cr.pop_group_to_source()
            cr.paint_with_alpha(t)

    def __draw_column(self, cr, side, left, wide):
        """
            Draw the songs, or the artists and albums
            @param cr as cairo.Context
            @param side as int
            @param left as float
            @param wide as float
        """
        (top, room) = (SHADE + SIDE, self.__room)
        cr.save()
        cr.rectangle(left - 6, top, wide + 12, room)
        cr.clip()
        y = top - self.__scroll[side]
        chosen = self.__lines[self.__at] if self.__at >= 0 else None
        for (i, (kind, value, high)) in enumerate(self.__columns[side]):
            if y + high > top and y < top + room:
                if kind in ("group", "none"):
                    write(self, cr, value, left + 8, y + 5, wide - 16,
                          12.5 if kind == "group" else 14, TEXT2)
                else:
                    if chosen is not None and chosen[2:] == (side, i) or\
                            self.__hover == (side, i):
                        rounded(cr, left, y, wide, high - 2, 5)
                        cr.set_source_rgb(*rgb("#363b44"))
                        cr.fill()
                    if kind == "song":
                        self.__draw_song(cr, value, left, y, wide)
                    else:
                        self.__draw_picture(cr, kind, value, left, y, wide)
            y += high
        cr.restore()
        most = self.__tall[side] - room
        if most > 0:
            tall = max(30, room * room / self.__tall[side])
            rounded(cr, left + wide + 2, top + (room - tall) *
                    self.__scroll[side] / most, 4, tall, 2)
            cr.set_source_rgba(1, 1, 1, 0.25)
            cr.fill()

    def __draw_song(self, cr, row, x, y, wide):
        """
            Draw a song
            @param cr as cairo.Context
            @param row as Row
            @param x as float
            @param y as float
            @param wide as float
        """
        room = wide - 16 - 52
        (w, h) = write(self, cr, marked(row.name, self.__words), x + 8,
                       y + 7, room * (0.64 if row.artists else 1), 14,
                       TEXT, markup=True)
        write(self, cr, marked(row.artists, self.__words), x + 18 + w,
              y + 8.5, room - w - 14, 12.5, TEXT2, markup=True)
        write(self, cr, ms(row.duration), x + wide - 60, y + 8.5, 52, 12.5,
              TEXT2, right=True)

    def __draw_picture(self, cr, kind, value, x, y, wide):
        """
            Draw an artist or an album
            @param cr as cairo.Context
            @param kind as str
            @param value as (str, int)/Tile
            @param x as float
            @param y as float
            @param wide as float
        """
        if kind == "artist":
            (key, name) = ("p" + value[0], value[0])
            under = "1 song" if value[1] == 1 else "%d songs" % value[1]
        else:
            (key, name, under) = (value.key, value.name, value.artists)
        cover = self.__covers.get(key)
        cr.save()
        cr.translate(x + 8, y + 5)
        if cover is not None:
            cr.scale(48 / cover.thumb_size, 48 / cover.thumb_size)
            cr.set_source_surface(cover.thumb, 0, 0)
            cr.paint()
        else:
            cr.rectangle(0, 0, 48, 48)
            cr.set_source_rgb(*(accent.tile(name, "#2a2d33")
                                if self.__covers.is_missing(key)
                                else rgb("#2a2d33")))
            cr.fill()
        cr.restore()
        write(self, cr, marked(name, self.__words), x + 68, y + 10,
              wide - 78, 14, TEXT, markup=True)
        write(self, cr, marked(under, self.__words), x + 68, y + 30,
              wide - 78, 12.5, TEXT2, markup=True)

    def __draw_foot(self, cr, x, y, w):
        """
            Draw the way to all songs, and the grip
            @param cr as cairo.Context
            @param x as float
            @param y as float
            @param w as float
        """
        cr.rectangle(x, y, w, 1)
        cr.set_source_rgb(*rgb("#2b2f36"))
        cr.fill()
        count = len(self.track_ids)
        if count:
            on = self.__hover == "all" or self.__at >= 0 and\
                self.__lines[self.__at][0] == "all"
            write(self, cr, "Show this song on a page" if count == 1 else
                  "Show all %s songs on a page" % (
                      count if count < 200 else "the"),
                  x + SIDE + 8, y + 10, w / 2 - 50, 13,
                  "#ffffff" if on else "#c3c8d0", on)
        hot = self.__hover in ("down", "both") or\
            self.__drawn_to in ("down", "both")
        rounded(cr, x + w / 2 - 20, y + FOOT - 12, 40, 4, 2)
        cr.set_source_rgb(*rgb("#aab0ba" if hot else "#4a4f58"))
        cr.fill()
        hot = self.__hover == "both" or self.__drawn_to == "both"
        cr.set_source_rgb(*rgb("#aab0ba" if hot else "#5a606a"))
        cr.set_line_width(1.5)
        for i in (6, 11):
            cr.move_to(x + w - 5 - i, y + FOOT - 5)
            cr.line_to(x + w - 5, y + FOOT - 5 - i)
            cr.stroke()

#######################
# PRIVATE: THE MOUSE  #
#######################
    def __find(self, x, y):
        """
            What is under a point
            @param x as float
            @param y as float
            @return (int, int)/str/None
        """
        (w, h) = self.__size
        (x, y) = (x - SHADE, y - SHADE)
        if not (0 <= x < w and 0 <= y < h):
            return None
        if x > w - 22 and y > h - 22:
            return "both"
        if y > h - 16:
            return "down"
        if x > w - 7:
            return "aside"
        if y > h - FOOT:
            return "all" if x < w / 2 - 40 and self.track_ids else None
        for (side, (left, wide)) in enumerate(self.__sides()):
            if left - SHADE <= x < left - SHADE + wide:
                at = y - SIDE + self.__scroll[side]
                for (i, (kind, value, high)) in enumerate(
                        self.__columns[side]):
                    if 0 <= at < high:
                        return (side, i) if kind not in ("group", "none")\
                            else None
                    at -= high
        return None

    def __on_motion(self, widget, event):
        if self.__drawn_to is not None:
            (x, y, wide, high) = self.__pressed
            if self.__drawn_to in ("aside", "both"):
                self.__wide = max(LEAST[0], int(wide + event.x_root - x))
            if self.__drawn_to in ("down", "both"):
                self.__high = max(LEAST[1], int(high + event.y_root - y))
            self.queue_resize()
            return True
        hover = self.__find(event.x, event.y)
        if hover != self.__hover:
            self.__hover = hover
            self.get_window().set_cursor(Gdk.Cursor.new_from_name(
                self.get_display(), {"down": "ns-resize",
                                     "aside": "ew-resize",
                                     "both": "nwse-resize"}.get(
                    hover, "pointer")) if hover is not None else None)
            self.queue_draw()
        return True

    def __on_leave(self, widget, event):
        if self.__drawn_to is None:
            self.__hover = None
            self.queue_draw()

    def __on_press(self, widget, event):
        if event.button != 1:
            return True
        found = self.__find(event.x, event.y)
        if found in ("down", "aside", "both"):
            (w, h) = self.__size
            self.__pressed = (event.x_root, event.y_root, w, h)
            self.__drawn_to = found
        else:
            self.__pressed = found
        return True

    def __on_release(self, widget, event):
        if event.button != 1:
            return True
        if self.__drawn_to is not None:
            self.__drawn_to = None
            App().settings.set_value("finds-size", GLib.Variant(
                "(ii)", (self.__wide, self.__high)))
            self.queue_draw()
            return True
        found = self.__find(event.x, event.y)
        if found is None or found != self.__pressed:
            return True
        if found == "all":
            self.__choose("all", self.__typed)
            return True
        (side, i) = found
        (kind, value, high) = self.__columns[side][i]
        self.__choose(kind, value.track_id if kind == "song" else
                      value.album_id if kind == "album" else value[0])
        return True

    def __on_scroll(self, widget, event):
        (dx, dy, fingers) = wheel(event)
        (first, second) = self.__sides()
        side = 1 if event.x >= second[0] - 12 else 0
        self.__scroll[side] = max(0, min(
            self.__scroll[side] + dy * ROW * 2,
            max(0, self.__tall[side] - self.__room)))
        self.__hover = self.__find(event.x, event.y)
        self.queue_draw()
        return True

    def __on_loaded(self, covers, key):
        """
            A picture arrived
            @param covers as Covers
            @param key as str
        """
        if self.get_visible():
            self.queue_draw()
