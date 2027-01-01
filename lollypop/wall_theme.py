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
import gi
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from colorsys import hls_to_rgb, rgb_to_hls  # noqa: E402
from math import pi  # noqa: E402

from lollypop.wall_accent import accent  # noqa: E402

"""
    How the wall looks: its colours, its letters, its icons and its easing.
    The mock-up it follows: design/mockups/layout-5.html
"""

# What the app is called, wherever it says so, and what the desktop knows its
# window, its icon, its menu entry, its settings and its place on the message
# bus by (dev/install-menu.sh reads both). The library's folder: define.py
NAME = "Canzone"
IDENTITY = "org.digitalenchanter.Canzone"
VERSION = "1.4.0"
HOME = "https://digitalenchanter.org/apps/canzone/"
# How it introduces itself to the encyclopaedias it asks
AGENT = "%s/%s ( %s )" % (NAME, VERSION, HOME)

GROUND = "#0d0e10"
LINE = "#08090a"
RAISED = "#202329"
TEXT = "#eef0f3"
TEXT2 = "#a9aeb7"

# The distance from cover to cover. A resting cover is REST of it, the one
# under the mouse GROWN: the size the covers had when they touched, a bit less
PITCH = 192
REST = 0.875
GROWN = 0.965

GROW_MS = 220     # a cover under the mouse
MOVE_MS = 280     # the covers making room for an opened one

# Its edge is the window's own. A theme's shadow is black, and on a dark desktop
# nobody sees that: so a fine line around it, and in front a glow in the
# colour the desktop marks things with (the theme says it, and says it again
# when it changes). Both states take the same room, or the window would jump,
# and no more than Mint's own shadow does: GTK keeps nearly three times the
# blur free, and MATE pushes a window aside whose empty margin leaves the screen.
# The window inside is rounded as the line around it is: some themes round it
# less, as KDE's, or not at all, as Mint's L, and the line would have gaps.
# One that lies against an edge of the screen is square ("tiled", or on GNOME
# by the side it lies at)
SIDES = ["", "-top", "-bottom", "-left", "-right"]


def colours():
    """
        The colours that change while it runs, as the style rules know them:
        the edge's, which is the desktop's own or else the theme's, and what
        is chosen, what stands on it and the closing cross, which are white,
        dark and grey unless somebody chose the desktop's colour for them
        @return str
    """
    (mark, on) = accent.marked
    return "".join("@define-color wall_%s %s;\n" % pair for pair in (
        ("edge", accent.of_desktop or "@theme_selected_bg_color"),
        ("mark", mark), ("on_mark", on),
        ("cross", accent.thin if accent.is_chosen else TEXT2)))


# The window carries the theme's colour in a place where nothing is drawn, the
# colour of an outline it doesn't have: so its style changes when the theme's
# colour does, also when only a sheet of colours is read anew, as KDE does
# it, and wall_accent hears of it
CSS = """
window.wall { background-color: #0d0e10; color: #eef0f3;
  outline-color: @theme_selected_bg_color; }
window.wall.csd.unified, window.wall.csd decoration { border-radius: 8px; }
window.wall.csd decoration { box-shadow:
  0 0 0 1px alpha(mix(@wall_edge, #eef0f3, 0.25), 0.55),
  0 0 9px 1px alpha(@wall_edge, 0.55),
  0 3px 9px 1px rgba(0, 0, 0, 0.5); }
window.wall.csd decoration:backdrop { box-shadow:
  0 0 0 1px rgba(169, 174, 183, 0.32), 0 0 9px 1px transparent,
  0 3px 9px 1px rgba(0, 0, 0, 0.4); }
""" + "".join("""
window.wall.csd.tiled%(side)s { border-radius: 0; }
window.wall.csd.tiled%(side)s decoration,
window.wall.csd.tiled%(side)s decoration:backdrop { border-radius: 0; box-shadow:
  0 0 0 1px rgba(169, 174, 183, 0.32), 0 0 0 20px transparent; }
""" % {"side": side} for side in SIDES) + """
window.wall.csd.maximized, window.wall.csd.fullscreen { border-radius: 0; }
window.wall.csd.maximized decoration, window.wall.csd.fullscreen decoration {
  border-radius: 0; box-shadow: none; }
.wall headerbar { background: none; background-image: none; border: 0;
  box-shadow: none; min-height: 62px; padding: 0 6px 0 8px; }
.wall headerbar button.titlebutton { color: #a9aeb7; background: none;
  border: 0; box-shadow: none; margin: 0; padding: 6px; }
.wall headerbar button.titlebutton.close { color: @wall_cross; }
.wall headerbar button.titlebutton:hover { color: #ffffff; }
.wall .corner { background-color: rgba(18, 20, 24, 0.90);
  border-radius: 24px; padding: 6px 2px; }
.wall .corner.lies { padding: 2px 6px; }
.wall .corner button.icon { min-width: 36px; min-height: 36px;
  margin: 2px 4px; }
.wall .corner.lies button.icon { margin: 4px 2px; }
.wall .corner.folded { padding: 2px 0; opacity: 0.72; }
.wall .corner.folded:hover { opacity: 1; }
@keyframes here { from { box-shadow: inset 0 0 0 3px #eef0f3; }
  to { box-shadow: inset 0 0 0 3px rgba(238, 240, 243, 0); } }
.wall .corner.here { animation: here 2200ms ease-in 1; }
.wall .corner scale.volume highlight { background: #4a4f58; }
.wall button.icon { background: none; background-image: none; border: 0;
  border-radius: 6px; box-shadow: none; padding: 0; min-width: 44px;
  min-height: 44px; outline-offset: -3px; }
.wall button.icon:hover { background-color: rgba(255, 255, 255, 0.09); }
.wall button.place { min-width: 40px; min-height: 40px; margin: 0 4px; }
.wall button.turns { border-radius: 10px; }
.wall button.turns.here, .wall button.turns.here:hover {
  background-color: @wall_mark; }
.wall.keys button.icon:focus { box-shadow: inset 0 0 0 2px #7a808a; }
.wall scrolledwindow, .wall viewport, .wall clamp { background: none; }
.wall entry.find { background: rgba(255, 255, 255, 0.085);
  background-image: none; border: 0;
  border-radius: 21px; box-shadow: none; color: #eef0f3; min-height: 42px;
  padding: 0 16px; font-size: 15px; caret-color: #eef0f3; }
.wall entry.find:focus { box-shadow: 0 0 0 2px #a9aeb7; }
.wall entry.find image { color: #a9aeb7; }
.wall scale.volume trough { background: #4a4f58; border: 0; min-height: 3px;
  border-radius: 2px; } .wall scale.volume highlight { background: #eef0f3;
  border: 0; min-height: 3px; border-radius: 2px; }
.wall scale.vertical.volume trough, .wall scale.vertical.volume highlight {
  min-height: 0; min-width: 3px; }
.wall scale.volume slider { background: #ffffff; border: 0; box-shadow: none;
  min-width: 12px; min-height: 12px; margin: -5px; border-radius: 6px; }
.wall scrollbar { background: transparent; border: 0; }
.wall scrollbar slider { background-color: #4a4f58; border: 3px solid
  transparent; border-radius: 8px; min-width: 6px; min-height: 40px; }
.wall scrollbar slider:hover { background-color: #7a808a; }
.wall progressbar trough { background: transparent; border: 0;
  min-height: 2px; } .wall progressbar progress { background: #eef0f3;
  border: 0; min-height: 2px; }
.wall treeview.view { background: none; color: #eef0f3;
  font-size: 14px; }
.wall treeview.view:hover { background: rgba(255, 255, 255, 0.08); }
.wall treeview.view:selected { background: rgba(255, 255, 255, 0.13);
  color: #ffffff; }
.wall treeview.view header button { background: none; color: #a9aeb7;
  border: 0; box-shadow: none; }
.wall undershoot, .wall overshoot { background: none; border: 0; }
.wall label.title1 { font-size: 24px; }
.wall label.title2 { font-size: 20px; }
.wall label.setting { font-size: 14.5px; }
.wall label.about, .wall .about label { color: #a9aeb7; font-size: 13px; }
.wall .about title { padding: 4px 0; } .wall .about selection {
  background: #4a4f58; }
.wall button.pill { background: rgba(255, 255, 255, 0.1);
  background-image: none; border: 0;
  border-radius: 19px; box-shadow: none; color: #eef0f3; font-size: 14px;
  min-height: 38px; padding: 0 20px; text-shadow: none; }
.wall button.pill:hover, .wall.keys button.pill:focus {
  background: rgba(255, 255, 255, 0.2); }
.wall button.pill:disabled { color: #6a707a; }
.wall button.pill.first { background: #eef0f3; color: #111316; }
.wall button.pill.first:hover, .wall.keys button.pill.first:focus {
  background: #ffffff; }
.wall button.pill.first:disabled { background: #4a4f58; color: #a9aeb7; }
.wall button.pill:active { background: #4a4f58; color: #ffffff; }
.wall .offer { background: rgba(24, 26, 31, .97); border-radius: 22px;
  padding: 18px 20px 18px 24px; }
.wall switch { background: #3a3f47; background-image: none; border: 0;
  border-radius: 14px; box-shadow: none; min-width: 48px; min-height: 28px;
  font-size: 1px; color: transparent; }
.wall switch:checked { background: @wall_mark; }
.wall.keys switch:focus { box-shadow: 0 0 0 2px #7a808a; }
.wall switch image { color: transparent; }
.wall switch slider { background: #a9aeb7; background-image: none; border: 0;
  border-radius: 11px; box-shadow: none; min-width: 22px; min-height: 22px;
  margin: 3px; }
.wall switch:checked slider { background: @wall_on_mark; }
.wall .choice { background: rgba(255, 255, 255, 0.1);
  border-radius: 19px; }
.wall .along { background: none; border: 0; }
.wall .choice button { background: none; background-image: none; border: 0;
  border-radius: 19px; box-shadow: none; color: #a9aeb7; font-size: 14px;
  min-height: 38px; padding: 0 18px; text-shadow: none; }
.wall .choice button:hover { color: #ffffff; }
.wall .choice button:checked { background: @wall_mark;
  color: @wall_on_mark; }
.wall.keys .choice button:focus { box-shadow: 0 0 0 2px #7a808a; }
.wall button.letter { background: none; background-image: none;
  border: 2px solid transparent; border-radius: 8px; box-shadow: none;
  color: #a9aeb7; font-size: 13px; padding: 5px 5px 3px; }
.wall button.letter:hover { background: rgba(255, 255, 255, 0.08);
  color: #eef0f3; }
.wall button.letter:checked { border-color: @wall_mark; color: #eef0f3; }
.wall.keys button.letter:focus { background: rgba(255, 255, 255, 0.08); }
.wall button.tile, .wall button.chapter, .wall button.swatch {
  background: none; background-image: none; border: 0; box-shadow: none;
  padding: 0; text-shadow: none; outline: none; }
.wall button.tile .picture { background: #202329; border-radius: 16px; }
.wall button.tile.small .picture { border-radius: 14px; }
.wall button.tile:hover .picture { background: #2a2e36; }
.wall button.tile:checked .picture { background: @wall_mark; }
.wall.tinted button.tile.petals:checked .picture { background: #202329;
  box-shadow: inset 0 0 0 3px @wall_mark; }
.wall.keys button.tile:focus .picture { box-shadow: 0 0 0 2px #7a808a; }
.wall button.swatch { border-radius: 9px; }
.wall button.swatch label { color: #a9aeb7; font-size: 13px; }
.wall button.swatch:hover label, .wall button.swatch:checked label {
  color: #eef0f3; }
.wall.keys button.swatch:focus { box-shadow: 0 0 0 2px #7a808a; }
.wall button.tile label { color: #a9aeb7; font-size: 14.5px; }
.wall button.tile:hover label, .wall button.tile:checked label {
  color: #eef0f3; }
.wall button.tile.small label { font-size: 13.5px; }
.wall button.chapter { border-radius: 13px; padding: 7px 10px 7px 8px; }
.wall button.chapter:hover { background: rgba(255, 255, 255, 0.06); }
.wall.keys button.chapter:focus { box-shadow: inset 0 0 0 2px #7a808a; }
.wall button.chapter .sign { border-radius: 10px; }
.wall button.chapter:checked .sign { background: @wall_mark; }
.wall button.chapter .head { color: #cfd3d9; font-size: 15.5px; }
.wall button.chapter:hover .head, .wall button.chapter:checked .head {
  color: #ffffff; }
.wall button.chapter .under { color: #7f8690; font-size: 12.5px; }
.wall button.chapter:checked .under { color: #a9aeb7; }
.wall .prefs .row { padding: 11px 0; }
.wall .prefs .row.after { padding: 0 0 11px; }
.wall .prefs label.setting { color: #eef0f3; font-size: 15.5px; }
.wall .prefs label.setting.off { color: #a9aeb7; }
.wall .prefs .large label.setting { font-size: 17px; }
.wall .prefs label.about { font-size: 13.5px; }
.wall label.lead { color: #a9aeb7; font-size: 14.5px; }
.wall label.heading { color: #a9aeb7; font-size: 13.5px; }
.wall label.note { color: #7f8690; font-size: 13.5px; }
.wall .where { background: rgba(255, 255, 255, 0.05); border-radius: 14px;
  padding: 8px 10px 8px 14px; }
.wall .where label { color: #a9aeb7; font-size: 14.5px; }
.wall .where button label { color: #eef0f3; }
.wall .way { background: rgba(255, 255, 255, 0.08); border-radius: 10px; }
.wall .needs:disabled { opacity: 0.4; }
.wall .needs button.pill.first:disabled { background: #eef0f3;
  color: #111316; }
.wall .back { background-color: rgba(18, 20, 24, 0.82); border-radius: 19px; }
.wall .back button.pill { padding: 0 18px 0 11px; }
.wall flowboxchild { padding: 0; } .wall flowboxchild:hover {
  background: none; }
.wall .empty { color: #a9aeb7; font-size: 16px; }
.wall.keys .nothing button.pill:focus { box-shadow: 0 0 0 2px #7a808a; }
"""

# Lines on a 24 by 24 ground, all in one stroke width
ICONS = {
    "recent": "".join('<rect x="%.1f" y="%.1f" width="5" height="5" rx=".9" '
                      'fill="COLOR" stroke="none"/>' % (3.5 + i % 3 * 6,
                                                        3.5 + i // 3 * 6)
                      for i in range(9)),
    "shelves": '<path d="M3.5 4h4.500v6H3.500zM10.500 4h4.500v6h-4.500z'
               'M3.500 14h4.500v6H3.500zM10.500 14h4.500v6h-4.500z"/>'
               '<path d="M18 5l2.700 2-2.700 2M18 15l2.700 2-2.700 2"/>',
    "az": '<path d="M3 10.500L6.700 3l3.700 7.500M4.200 8.300h5M3.500 13.500'
          'h6.400L3.500 21h6.400M17 4v16M13.700 16.700L17 20l3.300-3.300"/>',
    "za": '<path d="M3 10.500L6.700 3l3.700 7.500M4.200 8.300h5M3.500 13.500'
          'h6.400L3.500 21h6.400M17 20V4M13.700 7.300L17 4l3.300 3.300"/>',
    "newest": '<circle cx="9.5" cy="12" r="6.7"/><path d="M9.500 8.200V12'
              'l2.500 1.500M20 6v12M17.700 15.700L20 18l2.300-2.300"/>',
    "oldest": '<circle cx="9.5" cy="12" r="6.7"/><path d="M9.500 8.200V12'
              'l2.500 1.500M20 18V6M17.700 8.300L20 6l2.300 2.300"/>',
    "most": '<path d="M4 6h16M4 12h11M4 18h6"/>',
    # The wall's tiles, in columns of different heights
    "equalizer": "".join(
        '<rect x="%s" y="%s" width="5" height="5" rx=".9" '
        'fill="COLOR" stroke="none"/>' % (3.5 + c * 6, 15.5 - r * 6)
        for (c, high) in enumerate((2, 3, 1)) for r in range(high)),
    "shape-wall": '<rect x="4" y="4" width="6.6" height="6.6" rx=".6"/>'
                  '<rect x="13.4" y="4" width="6.6" height="6.6" rx=".6"/>'
                  '<rect x="4" y="13.4" width="6.6" height="6.6" rx=".6"/>'
                  '<rect x="13.4" y="13.4" width="6.6" height="6.6" '
                  'rx=".6"/>',
    "shape-side": '<rect x="8.2" y="6.5" width="7.6" height="11" rx=".6"/>'
                  '<path d="M5.2 9L2.2 12l3 3M18.8 9l3 3-3 3"/>',
    "shape-sphere": '<circle cx="12" cy="12" r="8.6"/>'
                    '<ellipse cx="12" cy="12" rx="3.7" ry="8.6"/>'
                    '<path d="M3.4 12h17.2M5 7.200c4.500 1.700 9.500 1.700 14 0'
                    'M5 16.800c4.500-1.700 9.500-1.700 14 0"/>',
    "shape-picture": '<rect x="3.6" y="3.6" width="16.8" height="16.8" '
                     'rx="1"/><path d="M3.6 9.200h16.800M3.6 14.800h16.800'
                     'M9.200 3.6v16.800M14.800 3.6v16.800" '
                     'stroke-width=".9"/><path d="M9.200 9.200h5.600v5.600'
                     'H9.200zM14.800 3.600h5.600v5.600h-5.600zM3.600 14.800'
                     'h5.600v5.600H3.600z" fill="COLOR" stroke="none"/>',
    "star": '<path d="M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.7-5.1-2.7-5.1 2.7 1-5.7'
            '-4.1-4 5.7-.8z"/>',
    "star-full": '<path d="M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.7-5.1-2.7-5.1 2.7 '
                 '1-5.7-4.1-4 5.7-.8z" fill="COLOR"/>',
    "popular": '<path d="M5 19.500v-6M12 19.500v-15M19 19.500v-10"/>',
    "albums": '<rect x="4" y="4" width="16" height="16" rx="1.5"/>'
              '<circle cx="12" cy="12" r="4.200"/>'
              '<circle cx="12" cy="12" r=".6" fill="COLOR"/>',
    "artists": '<circle cx="12" cy="8.500" r="3.800"/>'
               '<path d="M4.800 20c.6-4 3.500-6 7.200-6s6.600 2 7.200 6"/>',
    "songs": '<path d="M9 18V6l10-2v11.500"/><circle cx="6.500" cy="18" '
             'r="2.500"/><circle cx="16.500" cy="15.500" r="2.500"/>',
    "playlists": '<path d="M4 6.500h11M4 11.500h11M4 16.500h6"/>'
                 '<path d="M15 15v5.500l4.500-2.750z" fill="COLOR"/>',
    "play": '<path d="M7 4.500v15l12.500-7.500z" fill="COLOR"/>',
    "pause": '<path d="M7.500 5v14M16.500 5v14" stroke-width="3.600"/>',
    "next": '<path d="M5.500 5.500v13l9.500-6.500z" fill="COLOR"/>'
            '<path d="M18.500 5.500v13"/>',
    "prev": '<path d="M18.500 5.500v13L9 12z" fill="COLOR"/>'
            '<path d="M5.500 5.500v13"/>',
    "shuffle": '<path d="M3.500 7h3.200c4.300 0 5.300 10 9.800 10H20M3.500 '
               '17h3.200c1.900 0 3.100-1.900 4.100-4M13.200 10c.9-1.700 '
               '1.900-3 3.300-3H20"/><path d="M17.800 4.500L20.300 7l-2.500 '
               '2.500M17.800 14.500l2.500 2.500-2.500 2.500"/>',
    "volume": '<path d="M4 9.500v5h3.500L12 18.500v-13L7.500 9.500z"/>'
              '<path d="M15.500 9a4.200 4.200 0 0 1 0 6M18 6.500a7.800 '
              '7.800 0 0 1 0 11"/>',
    "close": '<path d="M6.500 6.500l11 11M17.500 6.500l-11 11"/>',
    # The parts of the preferences
    "line": '<rect x="3" y="8.5" width="18" height="7" rx="1.2"/>'
            '<path d="M9 4.500v15" stroke-width="2.2"/>',
    "folder": '<path d="M3.500 6.500a1 1 0 0 1 1-1h4.700l2.300 2.700h8a1 1 0 '
              '0 1 1 1V18a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1z"/>',
    "folder-off": '<path d="M3.500 6.500a1 1 0 0 1 1-1h4.700l2.300 2.700h8a1 '
                  '1 0 0 1 1 1V18a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1z"/>'
                  '<path d="M4.500 20.500l15-16.500"/>',
    "net": '<circle cx="12" cy="12" r="1.5" fill="COLOR"/><path d="M8.300 '
           '8.300a5.200 5.200 0 0 0 0 7.400M15.700 8.300a5.200 5.200 0 0 1 0 '
           '7.400M5.300 5.300a9.500 9.500 0 0 0 0 13.400M18.700 5.300a9.500 '
           '9.500 0 0 1 0 13.400"/>',
    "devices": '<path d="M13 15.500H4.500a1 1 0 0 1-1-1v-8a1 1 0 0 1 1-1h12a1 '
               '1 0 0 1 1 1V8M7 19.500h5M9.500 15.500v4"/><rect x="15" '
               'y="10.5" width="6" height="9.5" rx="1.2"/>',
    "cable": '<rect x="7.5" y="2.5" width="9" height="13" rx="1.5"/>'
             '<path d="M12 15.500V19a2.500 2.500 0 0 0 2.500 2.500H18M10.500 '
             '5.500h3"/>',
    "window": '<rect x="3.5" y="5" width="17" height="14" rx="1.5"/>'
              '<path d="M14.800 8.200l2.600 2.600M17.400 8.200l-2.600 2.600"/>',
    "about": '<circle cx="12" cy="12" r="8.6"/><path d="M12 11v5.500M12 '
             '7.500v.1" stroke-width="1.9"/>',
    "down": '<path d="M5 9l7 7 7-7"/>',
    "forward": '<path d="M9 5l7 7-7 7"/>',
    "backward": '<path d="M15 5l-7 7 7 7"/>',
    "few": '<rect x="5.5" y="5.5" width="13" height="13" rx=".6"/>',
    "many": "".join('<rect x="%.1f" y="%.1f" width="5.6" height="5.6" '
                    'rx=".6" fill="COLOR" stroke="none"/>' % (x, y)
                    for x in (5, 13.4) for y in (5, 13.4)),
    "up": '<path d="M5 15.500l7-7 7 7"/>',
    "fullscreen": '<path d="M4.500 9V4.500H9M15 4.500h4.500V9M19.500 15v4.500'
                  'H15M9 19.500H4.500V15"/>',
    "blur": '<rect x="7" y="7" width="10" height="10" rx="1"/>'
            '<path d="M3.500 4v16M20.500 4v16" stroke-dasharray="1.500 3"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/>'
                '<circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" '
                'r="2"/>',
}
STAR = [(12, 3.8), (14.5, 9), (20.2, 9.8), (16.1, 13.8), (17.1, 19.5),
        (12, 16.8), (6.9, 19.5), (7.9, 13.8), (3.8, 9.8), (9.5, 9)]


def rgb(color):
    """
        "#rrggbb" as three numbers from 0 to 1
        @param color as str
        @return (float, float, float)
    """
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def tone(color, light, most=0.42):
    """
        A cover's colour, calmed and brought to one lightness
        @param color as str
        @param light as float
        @param most as float => how much colour at most
        @return (float, float, float)
    """
    (h, l, s) = rgb_to_hls(*rgb(color))
    return hls_to_rgb(h, light, min(s, most))


def ease(t):
    """
        Quick at first, then gently to a stop
        @param t as float
        @return float
    """
    t = min(1, max(0, t))
    return 1 - (1 - t) ** 3


def now():
    """
        A clock for movements
        @return float (ms)
    """
    return GLib.get_monotonic_time() / 1000


def wheel(event):
    """
        How far the wheel turned, or two fingers moved over the touchpad. A
        notch of the wheel is 1; many mice tell every small part of it
        @param event as Gdk.EventScroll
        @return (float, float, bool) => right, down, True if by fingers
    """
    (found, x, y) = event.get_scroll_deltas()
    if not found:
        (x, y) = {Gdk.ScrollDirection.UP: (0, -1),
                  Gdk.ScrollDirection.DOWN: (0, 1),
                  Gdk.ScrollDirection.LEFT: (-1, 0),
                  Gdk.ScrollDirection.RIGHT: (1, 0)}.get(event.direction,
                                                         (0, 0))
    device = event.get_source_device()
    return (x, y, device is not None and
            device.get_source() == Gdk.InputSource.TOUCHPAD)


def ms(duration):
    """
        A song's length as people write it
        @param duration as int (ms)
        @return str
    """
    seconds = int(max(0, duration or 0) / 1000)
    if seconds >= 3600:
        return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60,
                                 seconds % 60)
    return "%d:%02d" % (seconds // 60, seconds % 60)


def wide(widget, text, size=14, bold=False):
    """
        How wide a line of text is, uncut
        @param widget as Gtk.Widget
        @param text as str
        @param size as float (px)
        @param bold as bool
        @return int (px)
    """
    layout = widget.create_pango_layout(text)
    font = widget.get_pango_context().get_font_description().copy()
    font.set_absolute_size(size * Pango.SCALE)
    font.set_weight(Pango.Weight.MEDIUM if bold else Pango.Weight.NORMAL)
    layout.set_font_description(font)
    return layout.get_pixel_size()[0]


def write(widget, cr, text, x, y, width, size=14, color=TEXT, bold=False,
          alpha=1, right=False, lines=1, markup=False):
    """
        Write one line, cut with dots where it doesn't fit
        @param widget as Gtk.Widget
        @param cr as cairo.Context
        @param text as str
        @param x as float
        @param y as float => top of the line
        @param width as float
        @param size as float (px)
        @param color as str
        @param bold as bool
        @param alpha as float
        @param right as bool => write against the right edge
        @param lines as int => how many lines at most
        @param markup as bool => the text has <b> in it
        @return (int, int) => the size it took
    """
    if width < 6:
        return (0, 0)
    layout = laid(widget, text, width, size, bold, lines, markup)
    if right:
        layout.set_alignment(Pango.Alignment.RIGHT)
    cr.set_source_rgba(*rgb(color), alpha)
    cr.move_to(x, y)
    PangoCairo.show_layout(cr, layout)
    return layout.get_pixel_size()


def laid(widget, text, width, size, bold, lines, markup=False):
    """
        Words as they will stand, cut with dots where they don't fit
        @param widget as Gtk.Widget
        @param text as str
        @param width as float
        @param size as float (px)
        @param bold as bool
        @param lines as int
        @param markup as bool
        @return Pango.Layout
    """
    layout = widget.create_pango_layout("" if markup else text)
    if markup:
        layout.set_markup(text, -1)
    font = widget.get_pango_context().get_font_description().copy()
    font.set_absolute_size(size * Pango.SCALE)
    font.set_weight(Pango.Weight.MEDIUM if bold else Pango.Weight.NORMAL)
    layout.set_font_description(font)
    layout.set_width(int(width * Pango.SCALE))
    layout.set_ellipsize(Pango.EllipsizeMode.END)
    if lines > 1:
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_height(-lines)
    return layout


def fitting(widget, text, width, size, least, lines, bold=True):
    """
        How large a name can be written and still be whole: as large as
        wanted, or smaller step by step, never smaller than the least
        @param widget as Gtk.Widget
        @param text as str
        @param width as float
        @param size as float (px) => wanted
        @param least as float (px)
        @param lines as int
        @param bold as bool
        @return float (px)
    """
    while size > least and width >= 6 and\
            laid(widget, text, width, size, bold, lines).is_ellipsized():
        size = max(least, size * 0.93)
    return size


def star(cr, x, y, size, filled, color="#ffffff", alpha=1):
    """
        Draw the star that marks a favourite
        @param cr as cairo.Context
        @param x as float
        @param y as float
        @param size as float
        @param filled as bool
        @param color as str
        @param alpha as float
    """
    cr.save()
    cr.translate(x, y)
    cr.scale(size / 24, size / 24)
    for (i, point) in enumerate(STAR):
        (cr.line_to if i else cr.move_to)(*point)
    cr.close_path()
    cr.set_source_rgba(*rgb(color), alpha)
    cr.set_line_width(1.7)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    if filled:
        cr.fill_preserve()
    cr.stroke()
    cr.restore()


def disc(cr, x, y, radius, alpha):
    """
        A dark round ground for a small button on a picture
        @param cr as cairo.Context
        @param x as float => centre
        @param y as float => centre
        @param radius as float
        @param alpha as float
    """
    cr.new_sub_path()
    cr.arc(x, y, radius, 0, 2 * pi)
    cr.set_source_rgba(0, 0, 0, 0.68 * alpha)
    cr.fill()


def rounded(cr, x, y, w, h, r):
    """
        Path of a rectangle with round corners
        @param cr as cairo.Context
        @param x as float
        @param y as float
        @param w as float
        @param h as float
        @param r as float
    """
    cr.new_sub_path()
    for (cx, cy, a) in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                        (x + r, y + h - r, 90), (x + r, y + r, 180)):
        cr.arc(cx, cy, r, a * pi / 180, (a + 90) * pi / 180)
    cr.close_path()


def icon(name, size, color, scale, window=None):
    """
        Draw an icon once and keep it
        @param name as str
        @param size as int
        @param color as str
        @param scale as int
        @param window as Gdk.Window
        @return cairo.Surface
    """
    key = (name, size, color, scale)
    if key not in icon.kept:
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" '
               'height="%d" viewBox="0 0 24 24" fill="none" stroke="%s" '
               'stroke-width="1.7" stroke-linecap="round" '
               'stroke-linejoin="round">%s</svg>') % (
                size * scale, size * scale, color,
                ICONS[name].replace("COLOR", color))
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.write(svg.encode("utf-8"))
        loader.close()
        icon.kept[key] = Gdk.cairo_surface_create_from_pixbuf(
            loader.get_pixbuf(), scale, window)
    return icon.kept[key]


icon.kept = {}


class IconButton(Gtk.Button):
    """
        A button that is only an icon and tells its name when pointed at
    """

    def __init__(self, name, tip, size=22, place=False, chosen=False):
        """
            Init button
            @param name as str => in ICONS
            @param tip as str
            @param size as int
            @param place as bool => leads to a page
            @param chosen as bool => when it is on it turns round: a dark
                   icon on a light square
        """
        Gtk.Button.__init__(self)
        self.__name = name
        self.__size = size
        self.__on = False
        self.__turns = place or chosen
        self.set_tooltip_text(tip)
        self.get_accessible().set_name(tip)
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.set_focus_on_click(False)
        self.set_valign(Gtk.Align.CENTER)
        self.get_style_context().add_class("icon")
        if place:
            self.get_style_context().add_class("place")
        if self.__turns:
            self.get_style_context().add_class("turns")
        self.__image = Gtk.Image()
        self.__image.show()
        self.add(self.__image)
        self.connect("state-flags-changed", self.__update)
        self.connect("notify::scale-factor", self.__update)
        if self.__turns:
            # Its colour may be the desktop's, and that changes
            told = accent.connect("changed", self.__update)
            self.connect("destroy", lambda x: accent.disconnect(told))
        self.__update()

    def set_icon(self, name, tip=None):
        """
            Change icon
            @param name as str
            @param tip as str
        """
        self.__name = name
        if tip is not None:
            self.set_tooltip_text(tip)
            self.get_accessible().set_name(tip)
        self.__update()

    def set_on(self, on):
        """
            Mark as the page shown, or as switched on
            @param on as bool
        """
        self.__on = on
        if self.__turns:
            # Whoever hears the buttons hears which one is on
            self.get_accessible().set_description("on" if on else "")
        if on:
            self.get_style_context().add_class("here")
        else:
            self.get_style_context().remove_class("here")
        self.__update()

    @property
    def is_on(self):
        """
            True if marked
            @return bool
        """
        return self.__on

    def __update(self, *ignore):
        """
            Draw the icon in the colour of its state
        """
        bright = self.__on or self.get_state_flags() & (
            Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.FOCUSED)
        dark = accent.marked[1] if accent.is_chosen else GROUND
        self.__image.set_from_surface(
            icon(self.__name, self.__size, dark if self.__turns and
                 self.__on else "#ffffff" if bright else TEXT2,
                 self.get_scale_factor(), self.get_window()))

