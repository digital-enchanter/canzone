"""Surround sound hidden in .wav files: python3 dev/tests/test_surround.py <a DTS .wav> [an ordinary .wav]. Decodes into nothing, in silence."""
import importlib.util
import os
import sys
import types

import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.modules["lollypop"] = types.ModuleType("lollypop")
log = sys.modules["lollypop.logger"] = types.ModuleType("lollypop.logger")
log.Logger = types.SimpleNamespace(warning=print)
spec = importlib.util.spec_from_file_location("surround", os.path.join(HERE, "..", "..", "lollypop", "surround.py"))
surround = importlib.util.module_from_spec(spec)
spec.loader.exec_module(surround)
Gst.init(None)
surround.prefer_sturdy_decoder()


def play(uri, seek=None, seconds=6):
    """Play a while from a place, return channels, how far it got and how it sounds"""
    bin_ = Gst.ElementFactory.make("playbin", None)
    bin_.set_property("flags", 0x2)
    sink = Gst.parse_bin_from_description("audioconvert ! audio/x-raw,format=F32LE ! appsink name=out sync=false max-buffers=0 emit-signals=true", True)
    bin_.set_property("audio-sink", sink)
    found = surround.surround_for(uri)
    if found:
        bin_.connect("source-setup", lambda b, s: setattr(s, "feeder", surround.Feeder(s, *found)))
    bin_.set_property("uri", "appsrc://" if found else uri)
    got = {"channels": 0, "from": None, "to": 0, "changes": 0, "count": 0, "error": None}
    loop = GLib.MainLoop()

    def sample(out):
        s = out.emit("pull-sample")
        if s is None:
            return Gst.FlowReturn.OK
        n = s.get_caps().get_structure(0).get_int("channels")[1]
        buf = s.get_buffer()
        import array
        values = array.array("f", buf.extract_dup(0, buf.get_size()))[0::n]
        got["channels"] = n
        got["changes"] += sum((a < 0) != (b < 0) for a, b in zip(values, values[1:]))
        got["count"] += len(values)
        t = buf.pts / Gst.SECOND
        got["from"] = t if got["from"] is None else got["from"]
        got["to"] = t
        if t > got["from"] + seconds:
            GLib.idle_add(loop.quit)
        return Gst.FlowReturn.OK

    def message(bus, m):
        if m.type == Gst.MessageType.ERROR:
            got["error"] = m.parse_error()[0].message
            loop.quit()
        if m.type == Gst.MessageType.EOS:
            got["ended"] = True
            loop.quit()
    bus = bin_.get_bus()
    bus.add_signal_watch()
    bus.connect("message", message)
    bin_.set_state(Gst.State.PAUSED)
    bin_.get_state(5 * Gst.SECOND)
    got["duration"] = bin_.query_duration(Gst.Format.TIME)[1] / Gst.SECOND
    if seek:
        bin_.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, seek * Gst.SECOND)
    sink.get_by_name("out").connect("new-sample", sample)
    bin_.set_state(Gst.State.PLAYING)
    GLib.timeout_add_seconds(15, loop.quit)
    loop.run()
    bin_.set_state(Gst.State.NULL)
    got["sound"] = "hiss" if got["count"] and got["changes"] / got["count"] > .3 else "music"
    return got


bad = 0
for (n, name) in enumerate(sys.argv[1:3]):
    uri = Gst.filename_to_uri(os.path.abspath(name))
    # from the start, from the middle, and over the end of the file, where a fragile decoder stopped the whole program
    end = (os.path.getsize(name) * 8 / 1411200 - 4) if n == 0 else 0
    for seek in (None, 120, int(end)) if n == 0 else (None,):
        g = play(uri, seek)
        ok = not g["error"] and g["sound"] == "music" and g["count"] > 0 and (n or g["channels"] == 6) and (not seek or abs(g["from"] - seek) < 2) and (seek is None or seek < 200 or g.get("ended"))
        bad += not ok
        print("ok  " if ok else "FAIL", os.path.basename(name)[:48], "from %s" % seek if seek else "from the start", "| %d channels, %s, %.1f s to %.1f s, length %.0f s, error %s" % (g["channels"], g["sound"], g["from"] or 0, g["to"], g["duration"], g["error"]))
sys.exit(bad)
