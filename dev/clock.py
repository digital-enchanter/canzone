# Loaded by lollypop-run when LOLLY_CLOCK is set: prints how long each page takes to appear.
import time as _t
from lollypop.view_lazyloading import LazyLoadingView as _V
_populate = _V.populate
def _timed(self, values, *a):  # noqa: E302
    n, t = len(values) if values else 0, _t.time()
    if n > 50:
        self.connect("initialized", lambda *x: print("[clock] %s: %d items ready after %.1f s" % (type(self).__name__, n, _t.time() - t), flush=True))
    return _populate(self, values, *a)
_V.populate = _timed  # noqa: E305


def _clock_search():
    # How long a search takes: the search itself, and until the page shows it
    from lollypop.search_local import LocalSearch
    from lollypop.view_search import SearchView
    get, timeout, finished = LocalSearch.get, SearchView.populate, SearchView._on_search_finished
    start = {}

    def timed_populate(self, *a):
        start["t"] = _t.time()
        return timeout(self, *a)

    def timed_get(self, *a):
        t = _t.time()
        result = get(self, *a)
        print("[clock] search %r: began after %.2f s, found in %.3f s" % (a[0], t - start["t"], _t.time() - t), flush=True)
        return result

    def timed_finished(self, handler, last):
        result = finished(self, handler, last)
        print("[clock] search on screen after %.2f s" % (_t.time() - start["t"]), flush=True)
        return result
    LocalSearch.get, SearchView.populate, SearchView._on_search_finished = timed_get, timed_populate, timed_finished


_clock_search()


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


import os as _os
if _os.environ.get("LOLLY_SILENT"):
    _silence()

if _os.environ.get("LOLLY_BREAK"):
    # Pretend the new window fails, to see the old one take over
    from lollypop import wall_window as _w

    def _broken(self):
        raise RuntimeError("broken on purpose")
    _w.WallWindow.setup = _broken
