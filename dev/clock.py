"""Loaded by lollypop-run when LOLLY_CLOCK is set: in a sealed test the music plays into nothing"""


def _silence():
    # In a test there is no sound card: play into nothing, at the real speed
    import gi as _gi
    _gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    from lollypop.player_bin import BinPlayer
    init = BinPlayer.__init__

    def silent(self, *a):
        init(self, *a)
        for playbin in (self._playbin1, self._playbin2):
            sink = Gst.ElementFactory.make("fakesink")
            sink.set_property("sync", True)
            playbin.set_property("audio-sink", sink)
    BinPlayer.__init__ = silent
    # And the file that plays by itself
    from lollypop import wall_single

    def nothing():
        sink = Gst.ElementFactory.make("fakesink")
        sink.set_property("sync", True)
        return sink
    wall_single.speaker = nothing


import os as _os
if _os.environ.get("LOLLY_SILENT"):
    _silence()

if _os.environ.get("LOLLY_BREAK"):
    # Pretend the window fails: the program says why, and ends
    from lollypop import wall_window as _w

    def _broken(self):
        raise RuntimeError("broken on purpose")
    _w.WallWindow.setup = _broken
