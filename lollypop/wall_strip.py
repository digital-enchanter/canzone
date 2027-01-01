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
from gi.repository import Gdk, GLib, Gtk

from math import pi

from lollypop.define import App
from lollypop.wall_accent import accent
from lollypop.wall_theme import ease, icon, now, rgb, rounded, tone, write

WIDE = 476
HIGH = 72
# What one can press, and how large it is drawn; and how much room each has
BUTTONS = (("prev", 21), ("play", 25), ("next", 21))
BUTTON = 40
END = 12          # beside the last one
EDGE = 22         # from the screen's edge
AROUND = 26       # room for its shadow
COME_MS = 240
GO_MS = 380
STAY_MS = 4200


class Strip(Gtk.Window):
    """
        Says which song begins, in a corner of the screen, and is gone after
        a few seconds, unless the mouse rests on it. Three buttons go back,
        stop and go on; a press anywhere else brings the player. It is no
        notification: nothing of it stays anywhere. It keeps away while the
        player itself is in front, or while a film or a game fills the screen
    """

    def __init__(self, covers):
        """
            Init strip
            @param covers as Covers
        """
        Gtk.Window.__init__(self, type=Gtk.WindowType.POPUP)
        self.__covers = covers
        self.__song = ("", "", None)
        self.__record = ""
        self.__came = 0
        self.__goes = 0
        self.__is_pointed = False
        # Where the mouse was when it came. A mouse that rests there doesn't
        # look at it, and a click meant for what was there is no press on it
        self.__rested = None
        # The button under the mouse, and the one that is held down
        self.__spot = self.__held = None
        self.__timeout_id = None
        self.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        self.set_accept_focus(False)
        self.set_app_paintable(True)
        self.set_default_size(WIDE + 2 * AROUND, HIGH + 2 * AROUND)
        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK |
                        Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.ENTER_NOTIFY_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self.__on_draw)
        self.connect("enter-notify-event", self.__on_cross, True)
        self.connect("leave-notify-event", self.__on_cross, False)
        self.connect("motion-notify-event", self.__on_motion)
        self.connect("button-press-event", self.__on_press)
        self.connect("button-release-event", self.__on_release)
        covers.connect("loaded", self.__on_loaded)
        accent.connect("changed", lambda x: self.queue_draw())
        App().player.connect("status-changed", self.__on_player)
        App().player.connect("current-changed", self.__on_player)

    def say(self, name, artists, key, record=""):
        """
            Show a song, if this is the moment for it
            @param name as str
            @param artists as str
            @param key as str/None => whose picture
            @param record as str => the record's name: without a picture
                   its colour goes by it
            @return bool
        """
        window = App().main_window
        if not App().settings.get_value("song-strip") or window.is_active():
            return False
        if "Wayland" in type(self.get_display()).__name__:
            # There a program can't say where its window goes. A
            # notification then, taken back after some seconds
            App().notify.send_track(App().player.current_track)
            return True
        if is_screen_filled(self):
            return False
        self.__song = (name, artists, key)
        self.__record = record or name
        if not self.get_visible() or self.__goes:
            self.__came = now()
            self.__is_pointed = False
            self.__rested = self.get_display().get_default_seat()\
                .get_pointer().get_position()[1:]
        self.__goes = 0
        self.__place()
        self.show()
        self.__follow()
        self.__stay()
        self.queue_draw()
        return True

    def leave(self):
        """
            Go, gently
        """
        if self.get_visible() and not self.__goes:
            self.__goes = now()
            self.__follow()

#######################
# PRIVATE             #
#######################
    def __place(self):
        """
            In the lower right corner of the screen one works on, above the
            panel
        """
        display = self.get_display()
        (screen, x, y) = display.get_default_seat().get_pointer()\
            .get_position()
        area = display.get_monitor_at_point(x, y).get_workarea()
        self.move(area.x + area.width - WIDE - EDGE - AROUND,
                  area.y + area.height - HIGH - EDGE - AROUND)
        self.__cut()

    def __cut(self):
        """
            With the desktop's effects switched off nothing can be seen
            through a window, and its shadow would be a black block: there
            the window ends where the card does
        """
        self.realize()
        shape = None
        if not self.get_screen().is_composited():
            mask = cairo.ImageSurface(cairo.FORMAT_A8, WIDE + 2 * AROUND,
                                      HIGH + 2 * AROUND)
            cr = cairo.Context(mask)
            cr.set_antialias(cairo.ANTIALIAS_NONE)
            rounded(cr, AROUND, AROUND, WIDE, HIGH, 8)
            cr.fill()
            shape = Gdk.cairo_region_create_from_surface(mask)
        self.get_window().shape_combine_region(shape, 0, 0)

    def __stay(self):
        if self.__timeout_id is not None:
            GLib.source_remove(self.__timeout_id)
        self.__timeout_id = GLib.timeout_add(STAY_MS, self.__on_time)

    def __on_time(self):
        self.__timeout_id = None
        if not self.__is_pointed:
            self.leave()
        return False

    def __follow(self):
        self.add_tick_callback(self.__on_tick)

    def __on_tick(self, *ignore):
        self.queue_draw()
        if self.__goes and now() - self.__goes > GO_MS:
            self.__goes = 0
            self.hide()
            return False
        return bool(self.__goes) or now() - self.__came < COME_MS + 40

    def __on_player(self, player):
        """
            Another song, or none: then there is nothing left to press
        """
        if player.current_track.id is None:
            self.leave()
        elif self.get_visible():
            self.queue_draw()

    def __is_meant(self, event):
        """
            Has the mouse moved since the strip came?
            @param event as Gdk.Event
            @return bool
        """
        if self.__rested is not None and abs(
                event.x_root - self.__rested[0]) + abs(
                event.y_root - self.__rested[1]) > 3:
            self.__rested = None
        return self.__rested is None

    def __on_cross(self, widget, event, is_pointed):
        """
            Looked at, it stays
        """
        self.__is_pointed = is_pointed and self.__is_meant(event)
        self.__point(self.__at(event.x, event.y) if self.__is_pointed
                     else None)
        if is_pointed:
            self.get_window().set_cursor(Gdk.Cursor.new_from_name(
                self.get_display(), "pointer"))
        else:
            self.__stay()

    def __at(self, x, y):
        """
            Which button is there
            @param x as float
            @param y as float
            @return str/None
        """
        n = (x - AROUND - WIDE + END) // BUTTON + len(BUTTONS)
        if 0 <= n < len(BUTTONS) and AROUND <= y < AROUND + HIGH:
            return BUTTONS[int(n)][0]
        return None

    def __point(self, spot):
        if spot != self.__spot:
            self.__spot = spot
            self.queue_draw()

    def __on_motion(self, widget, event):
        if self.__is_meant(event):
            self.__is_pointed = True
            self.__point(self.__at(event.x, event.y))

    def __on_press(self, widget, event):
        if not self.__is_meant(event) or now() - self.__came < COME_MS:
            # For what was there: it steps aside, the next one gets through
            self.__goes = 0
            self.hide()
            return True
        self.__held = self.__at(event.x, event.y)
        self.queue_draw()
        return True

    def __on_release(self, widget, event):
        """
            A button does what the same one in the player does, and the strip
            stays a while longer: one often wants to go on once more
        """
        (held, self.__held) = (self.__held, None)
        if not self.get_visible():
            return True
        spot = self.__at(event.x, event.y)
        if held is None and spot is None:
            self.leave()
            App().main_window.present_with_time(event.time)
        elif held == spot:
            player = App().player
            {"prev": player.prev, "play": player.play_pause,
             "next": player.next}[spot]()
            self.__stay()
        self.queue_draw()
        return True

    def __on_loaded(self, covers, key):
        if key == self.__song[2] and self.get_visible():
            self.queue_draw()

    def __on_draw(self, widget, cr):
        """
            Draw the strip
            @param widget as Gtk.Widget
            @param cr as cairo.Context
        """
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        t = ease((now() - self.__came) / COME_MS)
        alpha = t if not self.__goes else\
            1 - ease((now() - self.__goes) / GO_MS)
        if alpha <= 0:
            return True
        (name, artists, key) = self.__song
        cover = self.__covers.get(key) if key else None
        cr.push_group()
        cr.translate(AROUND, AROUND + 14 * (1 - t))
        # The shadow lies a little lower, so it begins under the card: or a
        # stripe of the desktop shines through between them
        for i in range(-5, AROUND - 6):
            rounded(cr, -i, -i + 4, WIDE + 2 * i, HIGH + 2 * i, 8 + i)
            cr.set_source_rgba(0, 0, 0,
                               0.24 * (1 - max(i, 0) / (AROUND - 6)) ** 2)
            cr.set_line_width(2)
            cr.stroke()
        rounded(cr, 0, 0, WIDE, HIGH, 8)
        cr.clip()
        cr.set_source_rgb(*tone(
            cover.color if cover else accent.left_by(self.__record, "#4a5568")
            if key and self.__covers.is_missing(key) else "#4a5568", 0.17,
            0.36))
        cr.paint()
        if cover is not None:
            cr.save()
            cr.rectangle(0, 0, HIGH, HIGH)
            cr.clip()
            cr.scale(HIGH / cover.size, HIGH / cover.size)
            cr.set_source_surface(cover.surface, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_GOOD)
            cr.paint()
            cr.restore()
        else:
            cr.rectangle(0, 0, HIGH, HIGH)
            cr.set_source_rgba(*rgb("#ffffff"), 0.06)
            cr.fill()
        left = HIGH + 16
        first = WIDE - END - len(BUTTONS) * BUTTON
        write(self, cr, name, left, 17 if artists else 26,
              first - left - 4, 15, "#ffffff", True)
        write(self, cr, artists, left, 40, first - left - 4, 13, "#d0d4da")
        for (i, (button, size)) in enumerate(BUTTONS):
            (x, y) = (first + (i + 0.5) * BUTTON, HIGH / 2)
            if button in (self.__spot, self.__held):
                cr.new_sub_path()
                cr.arc(x, y, BUTTON / 2 - 1, 0, 2 * pi)
                cr.set_source_rgba(1, 1, 1, 0.26 if button == self.__held
                                   else 0.15)
                cr.fill()
            if button == "play" and App().player.is_playing:
                button = "pause"
            cr.set_source_surface(icon(
                button, size, "#ffffff", self.get_scale_factor(),
                self.get_window()), x - size / 2, y - size / 2)
            cr.paint()
        cr.pop_group_to_source()
        cr.paint_with_alpha(alpha)
        return True


def is_screen_filled(widget):
    """
        True if the window in front fills its whole screen: a film, a game,
        a slide show. The desktop with its icons is a window too, as large as
        the screen, and in front once somebody clicks on it: no film
        @param widget as Gtk.Widget
        @return bool
    """
    display = widget.get_display()
    try:
        front = widget.get_screen().get_active_window()
        if front is None or\
                front.get_type_hint() == Gdk.WindowTypeHint.DESKTOP:
            return False
        # Or more than fills it: MATE counts the frame it has taken off
        frame = front.get_frame_extents()
        whole = display.get_monitor_at_window(front).get_geometry()
        return frame.x <= whole.x and frame.y <= whole.y and\
            frame.x + frame.width >= whole.x + whole.width and\
            frame.y + frame.height >= whole.y + whole.height
    except (AttributeError, TypeError):
        return False
