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

import ctypes
from array import array
from ctypes import (byref, c_char_p, c_float, c_int, c_uint,
                    c_ubyte, c_void_p, c_ssize_t, create_string_buffer)

"""
    All covers drawn by the graphics chip in one go. A cover is a stone: it
    knows its place on the wall, on the sphere and in the big picture, and
    the chip works out where it is on its way from one to the other. So a
    thousand covers cost the program next to nothing while they move.

    No new parts are needed: GTK itself brings libepoxy, which finds the
    chip's functions. The shaders are written so that a phone understands
    them too (GLSL ES 3.00).
"""

# The numbers the chip calls these by
ARRAY_BUFFER = 0x8892
BLEND = 0x0BE2
CLAMP = 0x812F
COLOR_ATTACHMENT0 = 0x8CE0
COLOR_BUFFER_BIT = 0x4000
COMPILE_STATUS = 0x8B81
DYNAMIC_DRAW = 0x88E8
FLOAT = 0x1406
FRAGMENT_SHADER = 0x8B30
FRAMEBUFFER = 0x8D40
LINEAR = 0x2601
LINEAR_MIPMAP_LINEAR = 0x2703
LINK_STATUS = 0x8B82
MAX_LAYERS = 0x88FF
ONE = 1
ONE_LESS_ALPHA = 0x0303
RENDERBUFFER = 0x8D41
RGB = 0x1907
RGB8 = 0x8051
RGBA = 0x1908
RGBA8 = 0x8058
STATIC_DRAW = 0x88E4
TEXTURE0 = 0x84C0
TEXTURE_2D_ARRAY = 0x8C1A
TEXTURE_BASE_LEVEL = 0x813C
TEXTURE_MAG = 0x2800
TEXTURE_MAX_LEVEL = 0x813D
TEXTURE_MIN = 0x2801
TEXTURE_S = 0x2802
TEXTURE_T = 0x2803
TRIANGLE_STRIP = 5
UNPACK_ALIGNMENT = 0x0CF5
UNSIGNED_BYTE = 0x1401
VERSION = 0x1F02
VERTEX_SHADER = 0x8B31

FUNCTIONS = {
    "ActiveTexture": (None, c_uint),
    "AttachShader": (None, c_uint, c_uint),
    "BindBuffer": (None, c_uint, c_uint),
    "BindFramebuffer": (None, c_uint, c_uint),
    "BindRenderbuffer": (None, c_uint, c_uint),
    "BindTexture": (None, c_uint, c_uint),
    "BindVertexArray": (None, c_uint),
    "BlendFunc": (None, c_uint, c_uint),
    "BufferData": (None, c_uint, c_ssize_t, c_void_p, c_uint),
    "BufferSubData": (None, c_uint, c_ssize_t, c_ssize_t, c_void_p),
    "Clear": (None, c_uint),
    "ClearColor": (None, c_float, c_float, c_float, c_float),
    "CompileShader": (None, c_uint),
    "CreateProgram": (c_uint,),
    "CreateShader": (c_uint, c_uint),
    "DeleteBuffers": (None, c_int, c_void_p),
    "DeleteFramebuffers": (None, c_int, c_void_p),
    "DeleteProgram": (None, c_uint),
    "DeleteRenderbuffers": (None, c_int, c_void_p),
    "DeleteShader": (None, c_uint),
    "DeleteTextures": (None, c_int, c_void_p),
    "DeleteVertexArrays": (None, c_int, c_void_p),
    "Disable": (None, c_uint),
    "DrawArraysInstanced": (None, c_uint, c_int, c_int, c_int),
    "Enable": (None, c_uint),
    "EnableVertexAttribArray": (None, c_uint),
    "Finish": (None,),
    "FramebufferRenderbuffer": (None, c_uint, c_uint, c_uint, c_uint),
    "GenBuffers": (None, c_int, c_void_p),
    "GenFramebuffers": (None, c_int, c_void_p),
    "GenRenderbuffers": (None, c_int, c_void_p),
    "GenTextures": (None, c_int, c_void_p),
    "GenVertexArrays": (None, c_int, c_void_p),
    "GetError": (c_uint,),
    "GetIntegerv": (None, c_uint, c_void_p),
    "GetProgramInfoLog": (None, c_uint, c_int, c_void_p, c_void_p),
    "GetProgramiv": (None, c_uint, c_uint, c_void_p),
    "GetShaderInfoLog": (None, c_uint, c_int, c_void_p, c_void_p),
    "GetShaderiv": (None, c_uint, c_uint, c_void_p),
    "GetString": (c_char_p, c_uint),
    "GetUniformLocation": (c_int, c_uint, c_char_p),
    "LinkProgram": (None, c_uint),
    "PixelStorei": (None, c_uint, c_int),
    "ReadPixels": (None, c_int, c_int, c_int, c_int, c_uint, c_uint,
                   c_void_p),
    "RenderbufferStorage": (None, c_uint, c_uint, c_int, c_int),
    "ShaderSource": (None, c_uint, c_int, c_void_p, c_void_p),
    "TexImage3D": (None, c_uint, c_int, c_int, c_int, c_int, c_int, c_int,
                   c_uint, c_uint, c_void_p),
    "TexParameteri": (None, c_uint, c_uint, c_int),
    "TexSubImage3D": (None, c_uint, c_int, c_int, c_int, c_int, c_int,
                      c_int, c_int, c_uint, c_uint, c_void_p),
    "Uniform1f": (None, c_int, c_float),
    "Uniform1i": (None, c_int, c_int),
    "Uniform4f": (None, c_int, c_float, c_float, c_float, c_float),
    "UniformMatrix3fv": (None, c_int, c_int, c_ubyte, c_void_p),
    "UseProgram": (None, c_uint),
    "VertexAttribDivisor": (None, c_uint, c_uint),
    "VertexAttribPointer": (None, c_uint, c_int, c_uint, c_ubyte, c_int,
                            c_void_p),
    "Viewport": (None, c_int, c_int, c_int, c_int),
}

VERTEX = """
layout(location=0) in vec2 corner;
layout(location=1) in vec4 place;    // sideways: number, on the wall: number + 1, each below 0 if unseen there; sphere: lon, lat
layout(location=2) in vec4 cells;    // in the picture: before, after; a letter: how narrow, below 0
layout(location=3) in vec4 before;   // the picture's colour there, and size
layout(location=4) in vec4 after;
layout(location=5) in vec4 looks;    // picture, fine picture, how fine, grown
layout(location=6) in vec4 state;    // size on the sphere, plays, loaded, delay

uniform vec4 uSize;                  // width, height, rest, how grown at most
uniform vec4 uShape;                 // from, to, how far, focal
uniform vec4 uFocal;                 // of each shape
uniform vec4 uWall;                  // across, pitch, scrolled, left
uniform vec4 uSide;                  // rows, pitch, scrolled, top
uniform vec4 uSideTo;
uniform vec4 uTurn;                  // how far the side has come, step on the sphere, frame shown, -
uniform mat3 uLook;                  // the sphere, turned
uniform vec4 uLean;                  // where the eye is in it; w: how dark it gets
uniform vec4 uPicture;               // cell, scrolled x, y, how much it is one picture
uniform vec4 uSwap;                  // how far from the old picture to the new, room between, px of a stone that is pointed at (0: 150)

out vec2 uv;
out vec3 vTarget;
flat out vec4 vLooks;
flat out float vWide;                // how much of its picture belongs to it: all, or a letter's strip at the left
out vec4 vState;                     // tint, shade, plays, loaded

float ease(float t) { return t < .5 ? 4. * t * t * t : 1. - pow(2. - 2. * t, 3.) / 2.; }

void flatly(vec2 p, float half_, float focal, out vec3 c, out vec3 u, out vec3 v) {
    float px = 2. / uSize.y;
    c = vec3((p.x - uSize.x * .5) * px, (uSize.y * .5 - p.y) * px, -focal);
    u = vec3(half_ * px, 0., 0.);
    v = vec3(0., half_ * px, 0.);
}

void pose(int shape, out vec3 c, out vec3 u, out vec3 v, out vec3 looks_) {
    float i = place.x, grow = looks.w;
    looks_ = vec3((shape == 0 ? place.y : place.x + .5) > 0. ? 1. : 0., 0., 1.);  // size, tint, shade
    if (shape == 0) {
        i = abs(place.y) - 1.;
        float row = floor(i / uWall.x + .0001);
        vec2 p = vec2(i - row * uWall.x + .5, row + .5) * uWall.y + vec2(uWall.w, -uWall.z);
        flatly(p, uWall.y * .5 * uSize.z * (1. + grow * uSize.w), uFocal.x, c, u, v);
    } else if (shape == 1) {
        i = i < 0. ? -i - 1. : i;
        float ca = floor(i / uSide.x + .0001), cb = floor(i / uSideTo.x + .0001);
        vec2 a = vec2(ca + .5, i - ca * uSide.x + .5) * uSide.y + vec2(-uSide.z, uSide.w);
        vec2 b = vec2(cb + .5, i - cb * uSideTo.x + .5) * uSideTo.y + vec2(-uSideTo.z, uSideTo.w);
        float t = ease(uTurn.x);
        flatly(mix(a, b, t), mix(uSide.y, uSideTo.y, t) * .5 * uSize.z * (1. + grow * uSize.w), uFocal.y, c, u, v);
    } else if (shape == 2) {
        float lon = place.z, lat = place.w;
        vec3 d = vec3(cos(lat) * sin(lon), sin(lat), -cos(lat) * cos(lon));
        float h = tan(uTurn.y * .5) * uSize.z * (1. + grow * uSize.w);
        c = uLook * (d * (1. - .10 * grow)) - uLean.xyz;
        u = uLook * vec3(cos(lon), 0., sin(lon)) * h;
        v = uLook * vec3(-sin(lat) * sin(lon), cos(lat), sin(lat) * cos(lon)) * h;
        float away = acos(clamp(-c.z / length(c), -1., 1.));
        looks_ = vec3(state.x, 0., mix(1., 1. - uLean.w * smoothstep(.25, 1.25, away), 1. - grow));
    } else {
        float t = ease(clamp(uSwap.x * 1.6 - state.w * .6, 0., 1.));
        vec2 p = (mix(cells.xy, cells.zw, t) + .5) * uPicture.x - uPicture.yz;
        float most = max(1. + uSize.w, (uSwap.z > 0. ? uSwap.z : 150.) / uPicture.x);
        flatly(p, uPicture.x * .5 * mix(1., uSize.z, uSwap.y) * mix(1., most, grow), uFocal.w, c, u, v);
        looks_ = vec3(mix(before.a, after.a, t), uPicture.w * (1. - grow), 1.);
    }
    if (cells.x < 0. && state.w < 2.) {
        // A letter is a narrow strip at the right of its place, where its covers follow. (A stone of a picture that lies under the next one may
        // have its place left of the window's edge: it is known by its delay)
        c += u * (1. + cells.x);
        u *= -cells.x;
    }
}

void main() {
    vec3 ca, ua, va, la, cb, ub, vb, lb;
    int from = int(uShape.x), to = int(uShape.y);
    pose(from, ca, ua, va, la);
    vec3 c = ca, u = ua, v = va, l = la;
    if (from != to) {
        pose(to, cb, ub, vb, lb);
        float t = ease(clamp(uShape.z * 1.7 - state.w * .7, 0., 1.));
        c = mix(ca, cb, t);
        u = mix(ua, ub, t);
        v = mix(va, vb, t);
        l = mix(la, lb, t);
    }
    float focal = uShape.w;
    float half_ = length(u) * focal / max(.02, -c.z) * uSize.y * .5;    // px on the screen
    float more = 1. + 1.5 / max(half_, .5);
    vec3 at = c + (u * corner.x + v * corner.y) * more * l.x;
    // Too near to the eye on its way: it steps aside
    float near = smoothstep(.10, .34, -c.z / focal * uFocal.x);
    if (from == to) near = 1.;
    uv = vec2(corner.x, -corner.y) * more * .5 + .5;
    gl_Position = l.x < .004 || near < .01 ? vec4(2., 2., 2., 1.) :
        vec4(at.x * focal * uSize.y / uSize.x, at.y * focal, 0., -at.z);
    vTarget = mix(before.rgb, after.rgb, step(.5, uSwap.x));
    vLooks = looks;
    vWide = cells.x < 0. && state.w < 2. ? -cells.x : 1.;
    vState = vec4(l.y, l.z, state.y * uTurn.z, state.z * near);
}
"""

FRAGMENT = """
uniform sampler2DArray uSmall;
uniform sampler2DArray uFine;
in vec2 uv;
in vec3 vTarget;
flat in vec4 vLooks;
flat in float vWide;
in vec4 vState;
out vec4 color;

void main() {
    vec2 px = max(fwidth(uv), vec2(1e-5));
    vec2 out_ = (abs(uv - .5) - .5) / px;          // px beyond the edge
    float cover = clamp(.5 - out_.x, 0., 1.) * clamp(.5 - out_.y, 0., 1.);
    vec2 at = clamp(uv, vec2(0.), vec2(1.)) * vec2(vWide, 1.);
    vec3 c = texture(uSmall, vec3(at, vLooks.x)).rgb;
    vec3 fine = texture(uFine, vec3(at, max(vLooks.y, 0.))).rgb;
    vec3 mean = textureLod(uSmall, vec3(.5, .5, vLooks.x), 12.).rgb;
    c = mix(c, fine, vLooks.z);
    c = mix(c, clamp(c + vTarget - mean, 0., 1.), vState.x);
    c = mix(vec3(.125, .137, .161), c, vState.w);
    c *= vState.y;
    c = mix(c, vec3(1.), vState.z * smoothstep(-5., -4., max(out_.x, out_.y)));
    color = vec4(c * cover, cover);
}
"""


class Gl:
    """
        The chip's functions, by their names without "gl"
    """

    def __init__(self):
        """
            Find them
        """
        library = ctypes.CDLL("libepoxy.so.0")
        for (name, types) in FUNCTIONS.items():
            # Each is a pointer that libepoxy fills in at the first call
            pointer = c_void_p.in_dll(library, "epoxy_gl" + name)
            setattr(self, name, _late(ctypes.CFUNCTYPE(*types), pointer))

    def one(self, make):
        """
            Make one of something
            @param make as callable => GenBuffers, GenTextures...
            @return int
        """
        number = c_uint(0)
        make(1, byref(number))
        return number.value

    def number(self, what):
        """
            Ask for a limit
            @param what as int
            @return int
        """
        value = c_int(0)
        self.GetIntegerv(what, byref(value))
        return value.value


def _late(kind, pointer):
    """
        A function that is looked up when it is first needed
        @param kind as ctypes function type
        @param pointer as c_void_p
        @return callable
    """
    kept = []

    def call(*args):
        if kept:
            return kept[0](*args)
        result = kind(pointer.value)(*args)
        # libepoxy knows the real one by now
        kept.append(kind(pointer.value))
        return result
    return call


class Headless:
    """
        The chip without a window: for tests, and for a desktop whose
        windows can't be drawn on by it. What it drew is read back
    """

    def __init__(self):
        """
            Ask for a place to draw that isn't on any screen
        """
        self.__egl = egl = ctypes.CDLL("libEGL.so.1")
        for name in ("eglGetPlatformDisplay", "eglCreateContext"):
            getattr(egl, name).restype = c_void_p
        egl.eglGetPlatformDisplay.argtypes = [c_uint, c_void_p, c_void_p]
        egl.eglInitialize.argtypes = [c_void_p, c_void_p, c_void_p]
        egl.eglChooseConfig.argtypes = [c_void_p, c_void_p, c_void_p, c_int,
                                        c_void_p]
        egl.eglCreateContext.argtypes = [c_void_p] * 4
        egl.eglMakeCurrent.argtypes = [c_void_p] * 4
        self.__display = egl.eglGetPlatformDisplay(0x31DD, None, None)
        if not self.__display or not egl.eglInitialize(self.__display, None,
                                                       None):
            raise RuntimeError("no display without a screen")
        egl.eglBindAPI(0x30A2)
        config = c_void_p()
        count = c_int()
        wanted = (c_int * 5)(0x3033, 0, 0x3040, 0x0008, 0x3038)
        egl.eglChooseConfig(self.__display, wanted, byref(config), 1,
                            byref(count))
        version = (c_int * 7)(0x3098, 3, 0x30FB, 3, 0x30FD, 1, 0x3038)
        self.__context = egl.eglCreateContext(
            self.__display, config if count.value else None, None, version)
        if not self.__context:
            raise RuntimeError("no drawing without a screen")
        self.make_current()
        self.gl = gl = Gl()
        self.__buffer = gl.one(gl.GenFramebuffers)
        self.__store = gl.one(gl.GenRenderbuffers)
        self.__size = (0, 0)
        self.__pixels = None

    def make_current(self):
        """
            Draw here from now on
        """
        self.__egl.eglMakeCurrent(self.__display, None, None, self.__context)

    def begin(self, w, h):
        """
            Get a sheet of this size
            @param w as int
            @param h as int
        """
        gl = self.gl
        self.make_current()
        gl.BindFramebuffer(FRAMEBUFFER, self.__buffer)
        if (w, h) != self.__size:
            self.__size = (w, h)
            self.__pixels = (c_ubyte * (w * h * 4))()
            gl.BindRenderbuffer(RENDERBUFFER, self.__store)
            gl.RenderbufferStorage(RENDERBUFFER, RGBA8, w, h)
            gl.FramebufferRenderbuffer(FRAMEBUFFER, COLOR_ATTACHMENT0,
                                       RENDERBUFFER, self.__store)

    def read(self):
        """
            What was drawn
            @return ctypes array => blue, green, red, -, from the bottom up
        """
        (w, h) = self.__size
        self.gl.ReadPixels(0, 0, w, h, 0x80E1, UNSIGNED_BYTE, self.__pixels)
        return self.__pixels


class Scene:
    """
        The covers and the chip
    """
    FIXED = 16       # numbers a stone keeps: place, cells, before, after
    LOOSE = 8        # numbers that change as it goes: looks, state
    TOP = 12         # stones that may be drawn over the others

    def __init__(self, gl, small=64, fine=320, slots=112):
        """
            Init scene; its context must be the current one
            @param gl as Gl
            @param small as int => px of the pictures all covers have
            @param fine as int => px of the pictures of those seen well
            @param slots as int => how many of these are kept
        """
        self.gl = gl
        self.small = small
        self.fine = fine
        self.slots = slots
        self.most = min(2048, gl.number(MAX_LAYERS))
        self.__layers = 0
        self.__count = 0
        self.__tops = 0
        version = (gl.GetString(VERSION) or b"").decode()
        head = "#version 300 es\nprecision highp float;\n" \
            "precision highp int;\nprecision highp sampler2DArray;\n" \
            if "OpenGL ES" in version else "#version 330 core\n"
        self.__program = self.__make_program(head + VERTEX, head + FRAGMENT)
        self.__uniforms = {}
        self.__array = gl.one(gl.GenVertexArrays)
        gl.BindVertexArray(self.__array)
        self.__corners = gl.one(gl.GenBuffers)
        corners = (c_float * 8)(-1, -1, 1, -1, -1, 1, 1, 1)
        gl.BindBuffer(ARRAY_BUFFER, self.__corners)
        gl.BufferData(ARRAY_BUFFER, 32, corners, STATIC_DRAW)
        (self.__fixed, self.__loose) = (gl.one(gl.GenBuffers),
                                        gl.one(gl.GenBuffers))
        self.__top = gl.one(gl.GenBuffers)
        self.__small = self.__make_pictures(small, 1)
        self.__fine = self.__make_pictures(fine, slots)
        gl.UseProgram(self.__program)
        gl.Uniform1i(self.__uniform("uSmall"), 0)
        gl.Uniform1i(self.__uniform("uFine"), 1)

    def forget(self):
        """
            Give everything back to the chip
        """
        gl = self.gl
        for (forget, number) in (
                (gl.DeleteTextures, self.__small),
                (gl.DeleteTextures, self.__fine),
                (gl.DeleteBuffers, self.__corners),
                (gl.DeleteBuffers, self.__fixed),
                (gl.DeleteBuffers, self.__loose),
                (gl.DeleteBuffers, self.__top),
                (gl.DeleteVertexArrays, self.__array)):
            forget(1, byref(c_uint(number)))
        gl.DeleteProgram(self.__program)

    def set_layers(self, count):
        """
            Make room for the small pictures of this many covers. What was
            there is lost
            @param count as int
        """
        gl = self.gl
        count = max(1, min(count, self.most))
        self.__layers = count
        gl.DeleteTextures(1, byref(c_uint(self.__small)))
        self.__small = self.__make_pictures(self.small, count)

    def put_small(self, layer, levels):
        """
            A cover's small picture has come
            @param layer as int
            @param levels as [(int, int, bytes)] => side, channels, pixels
        """
        self.__put(self.__small, layer, levels)

    def put_fine(self, slot, levels):
        """
            A cover's fine picture has come
            @param slot as int
            @param levels as [(int, int, bytes)]
        """
        self.__put(self.__fine, slot, levels)

    def set_stones(self, fixed, loose):
        """
            All stones anew
            @param fixed as array("f") => FIXED numbers each
            @param loose as array("f") => LOOSE numbers each
        """
        gl = self.gl
        self.__count = len(loose) // self.LOOSE
        self.__fill(self.__fixed, fixed)
        self.__fill(self.__loose, loose)
        gl.BindBuffer(ARRAY_BUFFER, self.__top)
        gl.BufferData(ARRAY_BUFFER, self.TOP * (self.FIXED + self.LOOSE) * 4,
                      None, DYNAMIC_DRAW)

    def change_stones(self, loose, first, count):
        """
            Some stones look different now
            @param loose as array("f") => of all stones
            @param first as int
            @param count as int
        """
        gl = self.gl
        size = self.LOOSE * 4
        (address, _) = loose.buffer_info()
        gl.BindBuffer(ARRAY_BUFFER, self.__loose)
        gl.BufferSubData(ARRAY_BUFFER, first * size, count * size,
                         address + first * size)

    def set_top(self, stones):
        """
            Stones to be drawn once more, over the others
            @param stones as [array("f")] => fixed and loose of each, at most TOP
        """
        gl = self.gl
        stones = stones[-self.TOP:]
        self.__tops = len(stones)
        if stones:
            whole = array("f")
            for stone in stones:
                whole.extend(stone)
            gl.BindBuffer(ARRAY_BUFFER, self.__top)
            gl.BufferSubData(ARRAY_BUFFER, 0, len(whole) * 4,
                             whole.buffer_info()[0])

    def draw(self, w, h, values, look):
        """
            Draw everything
            @param w as int => px
            @param h as int
            @param values as {str: (float, float, float, float)}
            @param look as [float] => the sphere's turn, nine numbers
        """
        gl = self.gl
        gl.Viewport(0, 0, w, h)
        # The window's own ground shows through
        gl.ClearColor(0, 0, 0, 0)
        gl.Clear(COLOR_BUFFER_BIT)
        if not self.__count:
            return
        gl.UseProgram(self.__program)
        for (name, value) in values.items():
            gl.Uniform4f(self.__uniform(name), *value)
        gl.UniformMatrix3fv(self.__uniform("uLook"), 1, 0,
                            (c_float * 9)(*look))
        gl.Enable(BLEND)
        gl.BlendFunc(ONE, ONE_LESS_ALPHA)
        for (unit, picture) in ((0, self.__small), (1, self.__fine)):
            gl.ActiveTexture(TEXTURE0 + unit)
            gl.BindTexture(TEXTURE_2D_ARRAY, picture)
        gl.BindVertexArray(self.__array)
        self.__point(self.__fixed, self.__loose, self.FIXED, self.LOOSE, 0)
        gl.DrawArraysInstanced(TRIANGLE_STRIP, 0, 4, self.__count)
        if self.__tops:
            step = self.FIXED + self.LOOSE
            self.__point(self.__top, self.__top, step, step, self.FIXED)
            gl.DrawArraysInstanced(TRIANGLE_STRIP, 0, 4, self.__tops)
        gl.BindVertexArray(0)

#######################
# PRIVATE             #
#######################
    def __uniform(self, name):
        if name not in self.__uniforms:
            self.__uniforms[name] = self.gl.GetUniformLocation(
                self.__program, name.encode())
        return self.__uniforms[name]

    def __point(self, fixed, loose, fixed_step, loose_step, loose_from):
        """
            Tell the chip where the stones' numbers lie
        """
        gl = self.gl
        gl.BindBuffer(ARRAY_BUFFER, self.__corners)
        gl.EnableVertexAttribArray(0)
        gl.VertexAttribPointer(0, 2, FLOAT, 0, 0, None)
        gl.VertexAttribDivisor(0, 0)
        for (buffer, step, start, first, count) in (
                (fixed, fixed_step, 0, 1, 4),
                (loose, loose_step, loose_from, 5, 2)):
            gl.BindBuffer(ARRAY_BUFFER, buffer)
            for i in range(count):
                gl.EnableVertexAttribArray(first + i)
                gl.VertexAttribPointer(first + i, 4, FLOAT, 0, step * 4,
                                       (start + i * 4) * 4)
                gl.VertexAttribDivisor(first + i, 1)

    def __fill(self, buffer, numbers):
        (address, count) = numbers.buffer_info()
        self.gl.BindBuffer(ARRAY_BUFFER, buffer)
        self.gl.BufferData(ARRAY_BUFFER, count * 4, address, DYNAMIC_DRAW)

    def __make_pictures(self, side, count):
        """
            Room for square pictures, each with its smaller ones
            @param side as int
            @param count as int
            @return int
        """
        gl = self.gl
        picture = gl.one(gl.GenTextures)
        gl.BindTexture(TEXTURE_2D_ARRAY, picture)
        sides = levels_of(side)
        for (i, s) in enumerate(sides):
            gl.TexImage3D(TEXTURE_2D_ARRAY, i, RGB8, s, s, count, 0, RGB,
                          UNSIGNED_BYTE, None)
        for (what, value) in ((TEXTURE_MIN, LINEAR_MIPMAP_LINEAR),
                              (TEXTURE_MAG, LINEAR),
                              (TEXTURE_S, CLAMP), (TEXTURE_T, CLAMP),
                              (TEXTURE_BASE_LEVEL, 0),
                              (TEXTURE_MAX_LEVEL, len(sides) - 1)):
            gl.TexParameteri(TEXTURE_2D_ARRAY, what, value)
        return picture

    def __put(self, picture, layer, levels):
        gl = self.gl
        gl.BindTexture(TEXTURE_2D_ARRAY, picture)
        gl.PixelStorei(UNPACK_ALIGNMENT, 4)
        for (i, (side, channels, pixels)) in enumerate(levels):
            gl.TexSubImage3D(TEXTURE_2D_ARRAY, i, 0, 0, layer, side, side, 1,
                             RGBA if channels == 4 else RGB, UNSIGNED_BYTE,
                             pixels)

    def __make_program(self, vertex, fragment):
        gl = self.gl
        program = gl.CreateProgram()
        for (kind, text) in ((VERTEX_SHADER, vertex),
                             (FRAGMENT_SHADER, fragment)):
            shader = gl.CreateShader(kind)
            gl.ShaderSource(shader, 1, (c_char_p * 1)(text.encode()), None)
            gl.CompileShader(shader)
            self.__check(shader, COMPILE_STATUS, gl.GetShaderiv,
                         gl.GetShaderInfoLog)
            gl.AttachShader(program, shader)
            gl.DeleteShader(shader)
        gl.LinkProgram(program)
        self.__check(program, LINK_STATUS, gl.GetProgramiv,
                     gl.GetProgramInfoLog)
        return program

    def __check(self, thing, what, ask, log):
        good = c_int(0)
        ask(thing, what, byref(good))
        if not good.value:
            text = create_string_buffer(2000)
            log(thing, 2000, None, text)
            raise RuntimeError(text.value.decode(errors="replace"))


def levels_of(side):
    """
        A picture's sides and those of its smaller ones, down to one point
        @param side as int
        @return [int]
    """
    sides = [side]
    while sides[-1] > 1:
        sides.append(max(1, sides[-1] // 2))
    return sides

