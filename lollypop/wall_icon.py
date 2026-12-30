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

import os
import subprocess

from gi.repository import GdkPixbuf, GLib

from lollypop.wall_theme import IDENTITY

"""
    Canzone's icon: four petals, on a dark tile or alone. "Can you make the
    same icon without the black background?" was the first thing anybody
    asked for, on the forum of Linux Mint, on 29 Dec 2026.
    A desktop looks into one's own folder of icons before the system's, so
    that is where the other one goes.
"""

SIZES = (16, 24, 32, 48, 64, 128, 256)
TILE = (
    "<defs><linearGradient id=\"gd\" x1=\"0\" y1=\"0\" x2=\"0\" y2=\"1\"><stop "
    "offset=\"0\" stop-color=\"#23262c\"/><stop offset=\"1\" "
    "stop-color=\"#0e0f12\"/></linearGradient></defs><rect x=\"16\" y=\"16\" "
    "width=\"480\" height=\"480\" rx=\"104\" fill=\"url(#gd)\"/>")
PETALS = (
    "<g transform=\"translate(256 256) rotate(180) translate(7 7)\">"
    "<clipPath id=\"pd0\"><path d=\"M8,0 L106.4,0 C131.58,0 152,20.42 "
    "152,45.6 L152,66.88 C152,113.89 113.89,152 66.88,152 L45.6,152 "
    "C20.42,152 0,131.58 0,106.4 L0,8 Q0,0 8,0 Z\"/></clipPath><g "
    "clip-path=\"url(#pd0)\"><rect width=\"152\" height=\"152\" "
    "fill=\"#c3352b\"/><g transform=\"rotate(-180 76 76)\"><circle cx=\"152\" "
    "cy=\"152\" r=\"30.4\" fill=\"none\" stroke=\"#a02420\" stroke-width=\"11.4\"/>"
    "<circle cx=\"152\" cy=\"152\" r=\"63.84\" fill=\"none\" stroke=\"#a02420\" "
    "stroke-width=\"11.4\"/><circle cx=\"152\" cy=\"152\" r=\"97.28\" "
    "fill=\"none\" stroke=\"#a02420\" stroke-width=\"11.4\"/><circle cx=\"152\" "
    "cy=\"152\" r=\"130.72\" fill=\"none\" stroke=\"#a02420\" "
    "stroke-width=\"11.4\"/></g></g></g><g transform=\"translate(256 256) "
    "rotate(270) translate(7 7)\"><clipPath id=\"pd1\"><path d=\"M8,0 "
    "L130.2,0 C161.02,0 186,24.98 186,55.8 L186,81.84 C186,139.37 "
    "139.37,186 81.84,186 L55.8,186 C24.98,186 0,161.02 0,130.2 L0,8 "
    "Q0,0 8,0 Z\"/></clipPath><g clip-path=\"url(#pd1)\"><rect width=\"186\" "
    "height=\"186\" fill=\"#f4b62c\"/><g transform=\"rotate(-270 93 93)\">"
    "<circle cx=\"98.58\" cy=\"87.42\" r=\"46.5\" fill=\"#fbdc85\"/></g></g></g>"
    "<g transform=\"translate(256 256) rotate(0) translate(7 7)\">"
    "<clipPath id=\"pd2\"><path d=\"M8,0 L106.4,0 C131.58,0 152,20.42 "
    "152,45.6 L152,66.88 C152,113.89 113.89,152 66.88,152 L45.6,152 "
    "C20.42,152 0,131.58 0,106.4 L0,8 Q0,0 8,0 Z\"/></clipPath><g "
    "clip-path=\"url(#pd2)\"><rect width=\"152\" height=\"152\" "
    "fill=\"#ec7a22\"/><g transform=\"rotate(0 76 76)\"><rect x=\"18.24\" "
    "y=\"91.2\" width=\"19.76\" height=\"60.8\" fill=\"#d3601a\"/><rect "
    "x=\"48.64\" y=\"51.68\" width=\"19.76\" height=\"100.32\" fill=\"#d3601a\"/>"
    "<rect x=\"79.04\" y=\"76\" width=\"19.76\" height=\"76\" fill=\"#d3601a\"/>"
    "<rect x=\"109.44\" y=\"30.4\" width=\"19.76\" height=\"121.6\" "
    "fill=\"#d3601a\"/></g></g></g><g transform=\"translate(256 256) "
    "rotate(90) translate(7 7)\"><clipPath id=\"pd3\"><path d=\"M8,0 "
    "L106.4,0 C131.58,0 152,20.42 152,45.6 L152,66.88 C152,113.89 "
    "113.89,152 66.88,152 L45.6,152 C20.42,152 0,131.58 0,106.4 L0,8 "
    "Q0,0 8,0 Z\"/></clipPath><g clip-path=\"url(#pd3)\"><rect width=\"152\" "
    "height=\"152\" fill=\"#7a1a2c\"/><g transform=\"rotate(-90 76 76)\">"
    "<circle cx=\"76\" cy=\"79.04\" r=\"34.96\" fill=\"#d98a8f\"/><circle "
    "cx=\"89.68\" cy=\"69.92\" r=\"30.4\" fill=\"#7a1a2c\"/></g></g></g><circle "
    "cx=\"256\" cy=\"256\" r=\"24\" fill=\"#0e0f12\"/><circle cx=\"256\" cy=\"256\" "
    "r=\"8.500\" fill=\"#f7f3ea\"/>")


def svg(alone):
    """
        The icon
        @param alone as bool => without the tile, the petals fill it
        @return str
    """
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="%s">%s%s</svg>'\
        % ("81 47 384 384" if alone else "0 0 512 512",
           "" if alone else TILE, PETALS)


def pixbuf(alone, size):
    """
        The icon as a picture
        @param alone as bool
        @param size as int => px
        @return GdkPixbuf.Pixbuf
    """
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.set_size(size, size)
    loader.write(svg(alone).encode("utf-8"))
    loader.close()
    return loader.get_pixbuf()


def wear(alone, home=None, system=None):
    """
        Hang the icon somebody chose where the desktop looks first. The usual
        one needs nothing there, if Canzone is installed
        @param alone as bool
        @param home as str/None => one's own folder, for tests
        @param system as [str]/None => the system's, for tests
    """
    base = (home or GLib.get_user_data_dir()) + "/icons/hicolor"
    folders = GLib.get_system_data_dirs() if system is None else system
    is_there = any(os.path.exists("%s/icons/hicolor/scalable/apps/%s.svg" % (
        folder, IDENTITY)) for folder in folders)
    for size in SIZES + (0,):
        folder = "%s/%s/apps" % (base, "%dx%d" % (size, size) if size else
                                 "scalable")
        name = "%s/%s.%s" % (folder, IDENTITY, "png" if size else "svg")
        if is_there and not alone:
            if os.path.exists(name):
                os.unlink(name)
            continue
        os.makedirs(folder, exist_ok=True)
        if size:
            pixbuf(alone, size).savev(name + "~", "png", [], [])
        else:
            with open(name + "~", "w") as f:
                f.write(svg(alone) + "\n")
        os.replace(name + "~", name)
    if os.path.isdir(base):
        # By its time a desktop knows that there is something new
        os.utime(base)
        if os.path.exists(base + "/icon-theme.cache"):
            subprocess.run(["gtk-update-icon-cache", "-q", "-t", "-f", base],
                           check=False)
