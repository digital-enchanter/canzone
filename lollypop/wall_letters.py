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
from colorsys import hls_to_rgb, rgb_to_hls
from math import ceil, sqrt
from random import Random

from PIL import Image, ImageDraw, ImageFont

"""
    How the tiles between the covers look: a letter, a month. Each is made of
    the records that stand behind it. The phone paints the same five
    (Letters.kt). Nothing here needs a window
"""

KINDS = (("divider", "Divider"), ("spines", "Spines"), ("window", "Window"),
         ("covers", "Covers"), ("plain", "Plain"))
# Abril Fatface by TypeTogether, Anton by Vernon Adams: both under the SIL
# Open Font License
FONTS = os.path.dirname(os.path.realpath(__file__)) + "/fonts/"
(SERIF, HEAVY) = (FONTS + "AbrilFatface-Regular.ttf",
                  FONTS + "Anton-Regular.ttf")
(PAPER, INK, GREY) = ((238, 234, 224), (20, 16, 30), (106, 114, 128))
# A to Z on five by seven cells, a row as one digit of 32
CELLS = ("ehhvhhhuhhuhhuehgggheuhhhhhuvgguggvvggugggehgnhhehhhvhhhe44444e"
         "72222ichikokihggggggvhrllhhhhpljhhhehhhhheuhhugggehhhliduhhukih"
         "fgge11uv444444hhhhhhehhhhha4hhhllrhhha4ahhhha4444v1248gv")
DIGITS = "0123456789abcdefghijklmnopqrstuv"


def needs(kind):
    """
        How many of the covers behind it a letter's picture is made of
        @param kind as str => see KINDS
        @return int
    """
    return {"spines": 24, "divider": 1, "plain": 0}.get(kind, 9)


def tone(color, light, most=0.42):
    """
        A cover's colour, calmed and brought to one lightness
        @param color as (int, int, int)
        @param light as float
        @param most as float => of its strength
        @return (int, int, int)
    """
    (h, _, s) = rgb_to_hls(*(c / 255 for c in color))
    return tuple(round(c * 255) for c in hls_to_rgb(h, light, min(s, most)))


def knows(font, letter):
    """
        True if a typeface has this letter, and not only the box or the gap
        that stands for all it doesn't have
        @param font as ImageFont
        @param letter as str
        @return bool
    """
    return bytes(font.getmask(letter)) != bytes(font.getmask("\uffff")) or\
        font.getbbox(letter) != font.getbbox("\uffff")


def strange(text, size):
    """
        What neither typeface can write, Cyrillic say or Greek, in whatever
        the computer has for it
        @param text as str
        @param size as int => px
        @return Image => "L", cut to its ink
    """
    import cairo
    from gi.repository import Pango, PangoCairo
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32,
                                 size * 2 * (len(text) + 1), size * 3)
    cr = cairo.Context(surface)
    layout = PangoCairo.create_layout(cr)
    font = Pango.FontDescription("Serif Bold")
    font.set_absolute_size(size * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_text(text, -1)
    cr.move_to(size / 2, size / 2)
    PangoCairo.show_layout(cr, layout)
    surface.flush()
    ink = Image.frombuffer("RGBA", (surface.get_width(),
                                    surface.get_height()),
                           bytes(surface.get_data()), "raw", "BGRA",
                           surface.get_stride(), 1).getchannel("A")
    return ink.crop(ink.getbbox() or (0, 0, 1, 1))


def write(image, text, face, box, fill, mask=None):
    """
        Text as large as a box allows; single letters all in one size
        @param image as Image
        @param text as str
        @param face as str => a font's file
        @param box as (float, float, float, float)
        @param fill as (int, int, int)
        @param mask as Image/None => what shows through the text instead
    """
    probe = ImageFont.truetype(face, 200)
    if not all(knows(probe, c) for c in text if c != " "):
        ink = strange(text, 200)
        (a, b, c, d) = probe.getbbox("M")
        high = min(box[3] - box[1], (d - b) * (box[2] - box[0]) / (c - a))\
            if len(text) == 1 else box[3] - box[1]
        much = min((box[2] - box[0]) / ink.width, high / ink.height)
        ink = ink.resize((max(1, round(ink.width * much)),
                          max(1, round(ink.height * much))), Image.LANCZOS)
        at = (round((box[0] + box[2] - ink.width) / 2),
              round((box[1] + box[3] - ink.height) / 2))
        if mask is None:
            image.paste(fill, (*at, at[0] + ink.width, at[1] + ink.height),
                        ink)
        else:
            shape = Image.new("L", image.size)
            shape.paste(ink, at)
            image.paste(mask, (0, 0), shape)
        return

    def sized(what):
        (a, b, c, d) = probe.getbbox(what)
        return 200 * min((box[2] - box[0]) / max(1, c - a),
                         (box[3] - box[1]) / max(1, d - b))
    size = min(sized("M"), sized(text)) if len(text) == 1 else sized(text)
    font = ImageFont.truetype(face, max(4, int(size)))
    (a, b, c, d) = font.getbbox(text)
    at = ((box[0] + box[2] - a - c) / 2, (box[1] + box[3] - b - d) / 2)
    if mask is None:
        ImageDraw.Draw(image).text(at, text, font=font, fill=fill)
    else:
        shape = Image.new("L", image.size)
        ImageDraw.Draw(shape).text(at, text, font=font, fill=255)
        image.paste(mask, (0, 0), shape)


def words(image, name, face, box, fill, mask=None):
    """
        A letter; or a month above its year
    """
    lines = name.split(" ")
    (x, y, u, v) = box
    if len(lines) == 1:
        return write(image, name, face, box, fill, mask)
    cut = y + (v - y) * 0.62
    write(image, lines[0], face, (x, y, u, cut), fill, mask)
    write(image, lines[1], face, (x, cut + (v - y) * 0.1, u, v), fill, mask)


def lifted(picture, side):
    """
        A small cover, brighter if it is dark: it must be seen on the dark
    """
    small = picture.convert("RGB").resize((side, side), Image.LANCZOS)
    return small.point(lambda v: int(v * 0.76 + 58))


def paint(name, many, w, h, kind, colors, pictures):
    """
        Paint one
        @param name as str => "B", "Dec 2026"
        @param many as int => how many stand behind it
        @param w as int
        @param h as int
        @param kind as str => see KINDS
        @param colors as [(int, int, int)] => of the covers behind it
        @param pictures as [Image] => these covers
        @return Image
    """
    colors = colors or [GREY]
    thin = w < h * 0.6
    if kind in ("window", "covers") and not pictures:
        kind = "divider"
    if kind == "covers" and (len(name) > 1 or w < 40 or
                             not "A" <= name <= "Z"):
        kind = "window"
    dark = tone(colors[0], 0.075)
    if kind == "spines":
        return spines(name, w, h, thin, colors)
    if kind == "window":
        image = Image.new("RGB", (w, h), dark)
        across = 1 if thin else ceil(sqrt(min(9, len(pictures))))
        cell = ceil(w / across)
        some = [lifted(p, cell) for p in pictures[:9]]
        seen = Image.new("RGB", (w, h))
        places = [(x, y) for y in range(0, h, cell)
                  for x in range(0, w, cell)]
        for (n, at) in enumerate(places):
            seen.paste(some[n % len(some)], at)
        words(image, name, HEAVY, (w * .08, h * .06, w * .92,
                                   h * .06 + w * 1.5) if thin else
              (w * .09, h * .07, w * .91, h * .93), None, seen)
        return image
    if kind == "covers":
        image = Image.new("RGB", (w, h), dark)
        cell = min(w * 0.92 / 5, h * 0.9 / 7)
        side = max(1, int(cell - max(1, cell * 0.07)))
        some = [lifted(p, side) for p in pictures]
        (left, top) = ((w - 5 * cell) / 2,
                       h * 0.06 if thin else (h - 7 * cell) / 2)
        rows = CELLS[(ord(name) - 65) * 7:][:7]
        places = [(x, y) for (y, r) in enumerate(rows) for x in range(5)
                  if DIGITS.index(r) >> (4 - x) & 1]
        for (n, (x, y)) in enumerate(places):
            image.paste(some[n % len(some)], (round(left + x * cell),
                                              round(top + y * cell)))
        return image
    two = " " in name
    if kind == "plain":
        (ground, ink) = ((36, 38, 44), (238, 240, 243))
    else:
        (ground, ink) = (tone(colors[0], .16, .46), tone(colors[0], .76, .72))
    image = Image.new("RGB", (w, h), ground)
    words(image, name, SERIF, (
        w * .14, h * .07, w * .86, h * .07 + w * (.8 if two else .74))
        if thin else (w * .19, h * .2, w * .81, h * (.76 if two else .74)),
        ink)
    if many and h * 0.085 > 6 and kind == "divider":
        write(image, str(many), SERIF, (w * .1, h * .89, w * .9, h * .945),
              tone(colors[0], .6, .5))
    return image


def spines(name, w, h, thin, colors):
    """
        Records on a shelf, seen from the side: each in its own colour, no
        two of one height, and the letter on a paper label before them
    """
    image = Image.new("RGB", (w, h), tone(colors[0], 0.055))
    draw = ImageDraw.Draw(image)
    chance = Random(name)
    each = w / (7.5 if thin else 23)
    gap = max(1, each * 0.14)
    (x, n) = (0, 0)
    while x < w:
        wide = each * (0.75 + chance.random() * 0.55)
        top = h * chance.choice((0, 0, 0.018, 0.034))
        light = 0.36 + chance.random() * 0.2
        color = colors[n % len(colors)]
        draw.rectangle((x, top, max(x, x + wide - gap - 1), h),
                       fill=tone(color, light, 0.74))
        # A sleeve's edge is round: a little light on one side of it
        draw.rectangle((x, top, x + max(0, wide * 0.22 - 1), h),
                       fill=tone(color, min(0.9, light + 0.13), 0.74))
        x += wide
        n += 1
    (top, bottom) = (h * .075, h * .075 + w * 1.22) if thin else (
        h * .22, h * .78)
    draw.rectangle((0, top, w, bottom), fill=PAPER)
    edge = (bottom - top) * 0.14
    words(image, name, HEAVY, (w * .12, top + edge, w * .88, bottom - edge),
          INK)
    return image


class Painter:
    """
        Paints them beside the window's own work: for the shapes and the
        preferences
    """

    def __init__(self, covers):
        """
            Init painter
            @param covers as Covers
        """
        self.__covers = covers
        self.__seen = {}

    def pixbuf(self, tile, side, kind, thin=1):
        """
            Paint a letter or a month
            @param tile as Tile => a mark
            @param side as int => px
            @param kind as str => see KINDS
            @param thin as float => a narrow one, at the left of a square:
                   the graphics chip shows no more of it
            @return GdkPixbuf.Pixbuf
        """
        from lollypop.wall_covers import color_of
        from lollypop.wall_pictures import from_pixbuf, to_pixbuf
        known = []
        for key in tile.behind[:needs(kind)]:
            kept = self.__seen.get(key)
            if kept is None:
                cover = self.__covers.load(key, self.__covers.size)
                if cover is None:
                    continue
                color = color_of(cover)
                kept = (tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)),
                        from_pixbuf(cover).resize((72, 72)))
                if len(self.__seen) > 1500:
                    self.__seen.clear()
                self.__seen[key] = kept
            known.append(kept)
        image = paint(tile.name, tile.count, round(side * thin), side, kind,
                      [color for (color, small) in known],
                      [small for (color, small) in known])
        if thin != 1:
            # Its edge goes on beside it: seen small, neighbours mix
            strip = image
            image = strip.crop((strip.width - 1, 0, strip.width, side))\
                .resize((side, side))
            image.paste(strip, (0, 0))
        return to_pixbuf(image)
