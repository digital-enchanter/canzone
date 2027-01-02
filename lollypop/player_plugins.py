# Copyright (c) 2014-2021 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
# Copyright (C) 2010 Jonathan Matthew (replay gain code)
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

from gi.repository import Gst

from threading import Lock

from lollypop.define import App, ReplayGain
from lollypop.logger import Logger
from lollypop.wall_bands import HZ, WIDTHS, filters_for, room, whole


class Chain:
    """
        The room and the bands of one chain of elements, and what is known
        of the sound that goes through them
    """

    def __init__(self, gate, room, equalizer):
        """
            Init chain
            @param gate as Gst.Pad => all sound comes to the room through it
            @param room as Gst.Element
            @param equalizer as Gst.Element
        """
        (self.gate, self.room, self.equalizer) = (gate, room, equalizer)
        # Samples a second. Nothing has played yet: as most music has it
        self.rate = 44100
        self.is_waiting = False


class PluginsPlayer:
    """
        Replay gain player
    """

    def __init__(self, playbin):
        """
            Init playbin
            @param playbin as Gst.bin
        """
        self.__equalizer = None
        self.__room = None
        self.__chain = None
        self.__gains = (0.0,) * len(HZ)
        self.__lock = Lock()
        self.__playbin = playbin
        self.build_audiofilter()

    def build_audiofilter(self):
        """
            Build audio filter
            audioconvert ! (rgvolume ! rglimiter ! audioconvert) !
            volume ! (volume ! equalizer) ! audiosink
        """
        try:
            audiobin = Gst.ElementFactory.make("bin", None)
            audioconvert_in = Gst.ElementFactory.make("audioconvert", None)
            audiobin.add(audioconvert_in)
            # Replay gain
            replay_gain = App().settings.get_enum("replay-gain")
            if replay_gain != ReplayGain.NONE:
                rgvolume = Gst.ElementFactory.make("rgvolume", None)
                rglimiter = Gst.ElementFactory.make("rglimiter", None)
                audioconvert_rg = Gst.ElementFactory.make("audioconvert", None)
                audiobin.add(rgvolume)
                audiobin.add(rglimiter)
                audiobin.add(audioconvert_rg)
                audioconvert_in.link(rgvolume)
                rgvolume.link(rglimiter)
                rglimiter.link(audioconvert_rg)
                if replay_gain == ReplayGain.ALBUM:
                    rgvolume.props.album_mode = 1
                else:
                    rgvolume.props.album_mode = 0
                rgvolume.props.pre_amp = App().settings.get_value(
                    "replay-gain-db").get_double()
                rglimiter.props.enabled = App().settings.get_value(
                    "replay-gain-limiter")

            # Internal volume manager
            self.volume = Gst.ElementFactory.make("volume", None)
            self.volume.props.volume = 1.0
            audiobin.add(self.volume)
            if replay_gain:
                audioconvert_rg.link(self.volume)
            else:
                audioconvert_in.link(self.volume)

            audiosink = Gst.ElementFactory.make("autoaudiosink", None)
            audiobin.add(audiosink)

            # Equalizer
            self.__equalizer = self.__room = self.__chain = None
            if App().settings.get_value("equalizer-enabled"):
                self.__equalizer = Gst.ElementFactory.make("equalizer-nbands",
                                                           None)
# GStreamer's GstIirEqualizerNBands sets up shelve filters for the first and
# last bands as corner cases. That was causing the "inverted slider" bug.
# As a workaround, we create two dummy bands at both ends of the spectrum.
# This causes the actual first and last adjustable bands to be
# implemented using band-pass filters.
# Comment from Clementine source code, thanks Clementine devs!
                self.__equalizer.set_property("num-bands", 18 + 2)
                for idx in [0, 19]:
                    band = self.__equalizer.get_child_by_index(idx)
                    band.set_property("freq", 0)
                    band.set_property("bandwidth", 0)
                    band.set_property("gain", 0)
                # Setup bandwidth, thanks again to Clementine project
                for idx in range(18):
                    band = self.__equalizer.get_child_by_index(idx + 1)
                    band.set_property("bandwidth", WIDTHS[idx])
                    band.set_property("freq", HZ[idx])
                # What goes up needs room above: the whole is turned down
                # first, or loud music would lose its tops
                self.__room = Gst.ElementFactory.make("volume", None)
                audiobin.add(self.__room)
                audiobin.add(self.__equalizer)
                self.volume.link(self.__room)
                self.__room.link(self.__equalizer)
                self.__equalizer.link(audiosink)
                self.__chain = Chain(self.volume.get_static_pad("src"),
                                     self.__room, self.__equalizer)
                # GStreamer works the bands out for the rate of the sound
                # that comes first, and keeps them whatever comes after
                self.__equalizer.get_static_pad("sink").add_probe(
                    Gst.PadProbeType.EVENT_DOWNSTREAM, self.__on_event,
                    self.__chain)
            else:
                self.volume.link(audiosink)

            audiobin.add_pad(Gst.GhostPad.new(
                "sink",
                audioconvert_in.get_static_pad("sink")))
            self.__playbin.set_property("audio-sink", audiobin)
            if self.__equalizer is not None:
                self.update_equalizer()
        except Exception as e:
            Logger.error("PluginsPlayer::init(): %s", e)

    def update_equalizer(self):
        """
            Update equalizer based on current settings
        """
        self.set_gains(App().settings.get_value("equalizer"))

    def set_gains(self, gains):
        """
            Let the music sound as the columns show
            @param gains as [float] => dB, eighteen
        """
        chain = self.__chain
        if chain is None:
            return
        try:
            self.__gains = tuple(whole(gains))
            with self.__lock:
                if chain.is_waiting:
                    # It takes the newest, whenever its turn comes
                    return
                chain.is_waiting = True
            # Between two pieces of sound, never while one is on its way
            # from the room to the bands: that one would come out with the
            # old room and the new bands, or the other way round. At once
            # if nothing plays; while it waits, when it goes on
            chain.gate.add_probe(Gst.PadProbeType.IDLE, self.__on_idle,
                                 chain)
        except Exception as e:
            Logger.error("PluginsPlayer::set_gains(): %s", e)

#######################
# PRIVATE             #
#######################
    def __settle(self, chain):
        """
            Set the room and the bands to what the columns show, for the
            rate of the sound that plays. Only ever called while no sound
            moves through this chain
            @param chain as Chain
        """
        with self.__lock:
            filters = filters_for(self.__gains, chain.rate)
            chain.room.props.volume = room(filters, chain.rate)
            for (idx, value) in enumerate(filters):
                chain.equalizer.get_child_by_index(idx + 1).set_property(
                    "gain", value)
            # GStreamer works them out again only when a value is another
            # one than before, and the rate is none of its values
            edge = chain.equalizer.get_child_by_index(0)
            edge.set_property("freq", 1)
            edge.set_property("freq", 0)

    def __on_idle(self, pad, info, chain):
        """
            No sound is on its way
            @param pad as Gst.Pad
            @param info as Gst.PadProbeInfo
            @param chain as Chain
        """
        try:
            with self.__lock:
                chain.is_waiting = False
            self.__settle(chain)
        except Exception as e:
            Logger.error("PluginsPlayer::__on_idle(): %s", e)
        return Gst.PadProbeReturn.REMOVE

    def __on_event(self, pad, info, chain):
        """
            The sound says how many samples a second it has, before the
            first of them comes: a song begins, or follows another without
            a gap
            @param pad as Gst.Pad
            @param info as Gst.PadProbeInfo
            @param chain as Chain
        """
        try:
            event = info.get_event()
            if event.type == Gst.EventType.CAPS:
                (known, rate) = event.parse_caps().get_structure(0).get_int(
                    "rate")
                if known and rate > 0:
                    chain.rate = rate
                    self.__settle(chain)
        except Exception as e:
            Logger.error("PluginsPlayer::__on_event(): %s", e)
        return Gst.PadProbeReturn.OK
