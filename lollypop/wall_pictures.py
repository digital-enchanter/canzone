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

from gi.repository import GdkPixbuf, GLib

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageStat

"""
    Pictures prepared for the stage. Everything here runs beside the window
"""


def from_pixbuf(pixbuf):
    """
        A picture as PIL wants it
        @param pixbuf as GdkPixbuf.Pixbuf
        @return Image
    """
    mode = "RGBA" if pixbuf.get_has_alpha() else "RGB"
    return Image.frombytes(
        mode, (pixbuf.get_width(), pixbuf.get_height()),
        pixbuf.read_pixel_bytes().get_data(), "raw", mode,
        pixbuf.get_rowstride()).convert("RGB")


def to_pixbuf(image):
    """
        A picture as the window wants it
        @param image as Image
        @return GdkPixbuf.Pixbuf
    """
    (w, h) = image.size
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(image.tobytes()), GdkPixbuf.Colorspace.RGB, False, 8,
        w, h, w * 3)


def cropped(image, w, h, high=0.5):
    """
        The part of a picture that fills a shape
        @param image as Image
        @param w as float
        @param h as float
        @param high as float => 0 keeps the top, 1 the bottom
        @return Image
    """
    (iw, ih) = image.size
    if iw * h > ih * w:
        wide = ih * w / h
        left = (iw - wide) / 2
        return image.crop((int(left), 0, int(left + wide), ih))
    tall = iw * h / w
    top = (ih - tall) * high
    return image.crop((0, int(top), iw, int(top + tall)))


def blurred(cover, w, h):
    """
        A cover as a ground for itself: only its light is left. A little
        grain keeps the soft colours from breaking into steps
        @param cover as Image
        @param w as int => the window
        @param h as int
        @return Image
    """
    (wide, tall) = (960, max(1, round(960 * h / w)))
    small = cropped(cover, w, h).resize((96, max(1, round(96 * h / w))),
                                        Image.BICUBIC)
    small = ImageEnhance.Color(small).enhance(1.35)
    # Neither a white cover nor a black one should decide how bright it is
    light = ImageStat.Stat(small.convert("L")).mean[0]
    small = ImageEnhance.Brightness(small).enhance(
        max(0.35, min(1.7, 82 / max(1, light))))
    ground = small.filter(ImageFilter.GaussianBlur(7)).resize(
        (wide, tall), Image.BICUBIC).filter(ImageFilter.GaussianBlur(26))
    grain = Image.effect_noise((wide, tall), 2.2)
    return ImageChops.add(ground, Image.merge("RGB", (grain,) * 3), 1, -128)


def filled(path, w, h, scale):
    """
        A photograph that fills the window
        @param path as str
        @param w as int
        @param h as int
        @param scale as int
        @return Image/None
    """
    image = Image.open(path).convert("RGB")
    if min(image.size) < 300:
        return None
    # Faces are in the upper half
    image = cropped(image, w, h, 0.28)
    wide = min(2560, w * scale)
    return image.resize((wide, max(1, round(wide * h / w))), Image.LANCZOS)
