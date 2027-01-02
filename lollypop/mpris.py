# Copyright (c) 2014-2021 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
# Copyright (c) 2016 Gaurav Narula
# Copyright (c) 2016 Felipe Borges <felipeborges@gnome.org>
# Copyright (c) 2013 Arnel A. Borja <kyoushuu@yahoo.com>
# Copyright (c) 2013 Vadim Rutkovsky <vrutkovs@redhat.com>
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

from gi.repository import Gio, Gst, GLib, Gtk

from random import randint

from lollypop.logger import Logger
from lollypop.define import App, ArtSize, Notifications
from lollypop.wall_single import single
from lollypop.wall_theme import IDENTITY, NAME


class Server:

    def __init__(self, con, path):
        method_outargs = {}
        method_inargs = {}
        for interface in Gio.DBusNodeInfo.new_for_xml(self.__doc__).interfaces:

            for method in interface.methods:
                method_outargs[method.name] = "(" + "".join(
                              [arg.signature for arg in method.out_args]) + ")"
                method_inargs[method.name] = tuple(
                    arg.signature for arg in method.in_args)

            con.register_object(path,
                                interface,
                                self.on_method_call,
                                None,
                                None)

        self.method_inargs = method_inargs
        self.method_outargs = method_outargs

    def on_method_call(self,
                       connection,
                       sender,
                       object_path,
                       interface_name,
                       method_name,
                       parameters,
                       invocation):

        args = list(parameters.unpack())
        for i, sig in enumerate(self.method_inargs[method_name]):
            if sig == "h":
                msg = invocation.get_message()
                fd_list = msg.get_unix_fd_list()
                args[i] = fd_list.get(args[i])

        try:
            if method_name == "Get" and args[1] not in self.GetAll(args[0]):
                raise ValueError("no such property: %s" % args[1])
            result = getattr(self, method_name)(*args)

            # out_args is atleast (signature1).
            # We therefore always wrap the result as a tuple.
            # Refer to https://bugzilla.gnome.org/show_bug.cgi?id=765603
            result = (result,)

            out_args = self.method_outargs[method_name]
            if out_args != "()":
                variant = GLib.Variant(out_args, result)
                invocation.return_value(variant)
            else:
                invocation.return_value(None)
        except Exception as e:
            # Whoever asks hears that it didn't work, and doesn't wait
            invocation.return_error_literal(
                Gio.dbus_error_quark(), Gio.DBusError.INVALID_ARGS, str(e))


class MPRIS(Server):
    """
    <!DOCTYPE node PUBLIC
    "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"
    "http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">
    <node>
        <interface name="org.freedesktop.DBus.Introspectable">
            <method name="Introspect">
                <arg name="data" direction="out" type="s"/>
            </method>
        </interface>
        <interface name="org.freedesktop.DBus.Properties">
            <method name="Get">
                <arg name="interface" direction="in" type="s"/>
                <arg name="property" direction="in" type="s"/>
                <arg name="value" direction="out" type="v"/>
            </method>
            <method name="Set">
                <arg name="interface_name" direction="in" type="s"/>
                <arg name="property_name" direction="in" type="s"/>
                <arg name="value" direction="in" type="v"/>
            </method>
            <method name="GetAll">
                <arg name="interface" direction="in" type="s"/>
                <arg name="properties" direction="out" type="a{sv}"/>
            </method>
        </interface>
        <interface name="org.mpris.MediaPlayer2">
            <method name="Raise">
            </method>
            <method name="Quit">
            </method>
            <property name="CanQuit" type="b" access="read" />
            <property name="Fullscreen" type="b" access="readwrite" />
            <property name="CanRaise" type="b" access="read" />
            <property name="HasTrackList" type="b" access="read"/>
            <property name="Identity" type="s" access="read"/>
            <property name="DesktopEntry" type="s" access="read"/>
            <property name="SupportedUriSchemes" type="as" access="read"/>
            <property name="SupportedMimeTypes" type="as" access="read"/>
        </interface>
        <interface name="org.mpris.MediaPlayer2.Player">
            <method name="Next"/>
            <method name="Previous"/>
            <method name="Pause"/>
            <method name="PlayPause"/>
            <method name="Stop"/>
            <method name="Play"/>
            <method name="Seek">
                <arg direction="in" name="Offset" type="x"/>
            </method>
            <method name="SetPosition">
                <arg direction="in" name="TrackId" type="o"/>
                <arg direction="in" name="Position" type="x"/>
            </method>
            <method name="OpenUri">
                <arg direction="in" name="Uri" type="s"/>
            </method>
            <signal name="Seeked">
                <arg name="Position" type="x"/>
            </signal>
            <property name="PlaybackStatus" type="s" access="read"/>
            <property name="LoopStatus" type="s" access="readwrite"/>
            <property name="Rate" type="d" access="readwrite"/>
            <property name="Shuffle" type="b" access="readwrite"/>
            <property name="Metadata" type="a{sv}" access="read">
            </property>
            <property name="Volume" type="d" access="readwrite"/>
            <property name="Position" type="x" access="read"/>
            <property name="MinimumRate" type="d" access="read"/>
            <property name="MaximumRate" type="d" access="read"/>
            <property name="CanGoNext" type="b" access="read"/>
            <property name="CanGoPrevious" type="b" access="read"/>
            <property name="CanPlay" type="b" access="read"/>
            <property name="CanPause" type="b" access="read"/>
            <property name="CanSeek" type="b" access="read"/>
            <property name="CanControl" type="b" access="read"/>
        </interface>
        <interface name="org.mpris.MediaPlayer2.ExtensionSetRatings">
            <method name="SetRating">\
                <arg direction="in" name="TrackId" type="o"/>
                <arg direction="in" name="Rating" type="d"/>\
            </method>\
            <property name="HasRatingsExtension" type="b" access="read"/>\
        </interface>
    </node>
    """
    __MPRIS_IFACE = "org.mpris.MediaPlayer2"
    __MPRIS_PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"
    __MPRIS_RATINGS_IFACE = "org.mpris.MediaPlayer2.ExtensionSetRatings"
    __MPRIS_LOLLYPOP = "org.mpris.MediaPlayer2." + NAME
    __MPRIS_PATH = "/org/mpris/MediaPlayer2"

    def __init__(self, app):
        self.__app = app
        self.__rating = None
        self.__lollypop_id = 0
        self.__single = None
        self.__metadata = {"mpris:trackid": GLib.Variant(
            "o",
            "/org/mpris/MediaPlayer2/TrackList/NoTrack")}
        self.__track_id = self.__get_media_id(0)
        self.__bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        Gio.bus_own_name_on_connection(self.__bus,
                                       self.__MPRIS_LOLLYPOP,
                                       Gio.BusNameOwnerFlags.NONE,
                                       None,
                                       None)
        Server.__init__(self, self.__bus, self.__MPRIS_PATH)
        App().player.connect("current-changed", self.__on_current_changed)
        App().player.connect("seeked", self.__on_seeked)
        App().player.connect("status-changed", self.__on_status_changed)
        App().player.connect("volume-changed", self.__on_volume_changed)
        App().player.connect("rate-changed", self.__on_rate_changed)
        # While a file plays by itself (wall_single) the desktop's buttons
        # and the media keys act on that, and afterwards on the music again
        single.connect("changed", self.__on_single_changed)

    def Raise(self):
        if single.is_open:
            single.card.present_with_time(Gtk.get_current_event_time())
        elif self.__app.show_window(False):
            self.__app.window.present_with_time(
                Gtk.get_current_event_time())

    def Quit(self):
        self.__app.quit()

    def Next(self):
        if single.is_open:
            single.go(1)
            return
        App().player.next()
        if App().settings.get_enum("notifications") == Notifications.MPRIS:
            App().notify.send_track(App().player.current_track)

    def Previous(self):
        if single.is_open:
            single.go(-1)
            return
        App().player.prev()
        if App().settings.get_enum("notifications") == Notifications.MPRIS:
            App().notify.send_track(App().player.current_track)

    def Pause(self):
        if single.is_open:
            single.pause()
        else:
            App().player.pause()

    def PlayPause(self):
        if single.is_open:
            single.play_pause()
        elif App().player.current_track.id is None:
            self.Play()
        else:
            App().player.play_pause()

    def Stop(self):
        if single.is_open:
            single.pause()
        else:
            App().player.stop()

    def Play(self):
        if single.is_open:
            single.play()
        elif App().player.current_track.id is None:
            # As a press on the window's own button
            if self.__app.show_window(False):
                App().window.play_again()
        else:
            App().player.play()

    def SetPosition(self, track_id, position):
        # Another song plays by now: then it isn't meant
        if track_id != self.__metadata["mpris:trackid"].get_string():
            return
        if single.is_open:
            single.seek(max(0, position / 1000))
        else:
            App().player.seek(max(0, position / 1000))

    def OpenUri(self, uri):
        App().open_uris([uri])

    def Seek(self, offset):
        if single.is_open:
            single.step(offset / 1000)
            return
        position = App().player.position
        App().player.seek(max(0, position + offset / 1000))

    def Seeked(self, position):
        self.__bus.emit_signal(
            None,
            self.__MPRIS_PATH,
            self.__MPRIS_PLAYER_IFACE,
            "Seeked",
            GLib.Variant.new_tuple(GLib.Variant("x", position)))

    def SetRating(self, track_id, rating):
        # We don't currently care about the trackId since
        # we have not yet implemented the TrackList interface.
        App().player.current_track.set_rate(int(rating * 5))

    def Get(self, interface, property_name):
        if property_name in ["CanQuit", "CanRaise", "CanSeek",
                             "CanControl", "HasRatingsExtension"]:
            return GLib.Variant("b", True)
        elif property_name == "HasTrackList":
            return GLib.Variant("b", False)
        elif property_name == "Shuffle":
            return GLib.Variant("b", False)
        elif property_name in ["Rate", "MinimumRate", "MaximumRate"]:
            return GLib.Variant("d", 1.0)
        elif property_name == "Identity":
            return GLib.Variant("s", NAME)
        elif property_name == "DesktopEntry":
            return GLib.Variant("s", IDENTITY)
        elif property_name == "SupportedUriSchemes":
            return GLib.Variant("as", ["file"])
        elif property_name == "SupportedMimeTypes":
            return GLib.Variant("as", ["application/ogg",
                                       "audio/x-vorbis+ogg",
                                       "audio/x-flac",
                                       "audio/mpeg"])
        elif property_name == "PlaybackStatus":
            return GLib.Variant("s", self.__get_status())
        elif property_name == "LoopStatus":
            return GLib.Variant("s", "None")
        elif property_name == "Metadata":
            return GLib.Variant("a{sv}", self.__metadata)
        elif property_name == "Volume":
            return GLib.Variant("d", App().player.volume)
        elif property_name == "Position":
            return GLib.Variant(
                "x",
                (single.sound.position if single.is_open
                 else App().player.position) * 1000)
        elif property_name == "CanPlay":
            return GLib.Variant("b", True)
        elif single.is_open and property_name in ["CanGoNext",
                                                  "CanGoPrevious"]:
            (count, many) = single.count
            return GLib.Variant("b", count < many if property_name ==
                                "CanGoNext" else count > 1)
        elif single.is_open and property_name == "CanPause":
            return GLib.Variant("b", True)
        elif property_name == "CanGoNext":
            return GLib.Variant("b", App().player.next_track.id is not None)
        elif property_name in ["CanGoPrevious", "CanPause"]:
            return GLib.Variant("b", App().player.current_track.id is not None)

    def GetAll(self, interface):
        ret = {}
        if interface == self.__MPRIS_IFACE:
            for property_name in ["CanQuit",
                                  "CanRaise",
                                  "HasTrackList",
                                  "Identity",
                                  "DesktopEntry",
                                  "SupportedUriSchemes",
                                  "SupportedMimeTypes"]:
                ret[property_name] = self.Get(interface, property_name)
        elif interface == self.__MPRIS_PLAYER_IFACE:
            for property_name in ["PlaybackStatus",
                                  "LoopStatus",
                                  "Rate",
                                  "Shuffle",
                                  "Metadata",
                                  "Volume",
                                  "Position",
                                  "MinimumRate",
                                  "MaximumRate",
                                  "CanGoNext",
                                  "CanGoPrevious",
                                  "CanPlay",
                                  "CanPause",
                                  "CanSeek",
                                  "CanControl"]:
                ret[property_name] = self.Get(interface, property_name)
        elif interface == self.__MPRIS_RATINGS_IFACE:
            ret["HasRatingsExtension"] = GLib.Variant("b", True)
        return ret

    def Set(self, interface, property_name, new_value):
        if property_name == "Volume":
            App().player.set_volume(new_value)

    def PropertiesChanged(self, interface_name, changed_properties,
                          invalidated_properties):
        self.__bus.emit_signal(None,
                               self.__MPRIS_PATH,
                               "org.freedesktop.DBus.Properties",
                               "PropertiesChanged",
                               GLib.Variant.new_tuple(
                                   GLib.Variant("s", interface_name),
                                   GLib.Variant("a{sv}", changed_properties),
                                   GLib.Variant("as", invalidated_properties)))

    def Introspect(self):
        return self.__doc__

#######################
# PRIVATE             #
#######################

    def __get_media_id(self, track_id):
        """
            TrackId's must be unique even up to
            the point that if you repeat a song
            it must have a different TrackId.
        """
        track_id = track_id + randint(10000000, 90000000)
        return GLib.Variant("o", "/org/gnome/Lollypop/TrackId/%s" % track_id)

    def __get_status(self):
        if single.is_open:
            return "Playing" if single.sound.is_playing else "Paused"
        state = App().player.get_status()
        if state == Gst.State.PLAYING:
            return "Playing"
        elif state == Gst.State.PAUSED:
            return "Paused"
        else:
            return "Stopped"

    def __update_metadata(self):
        self.__metadata = {}
        if single.is_open:
            # Nothing of it is kept anywhere: its picture isn't told
            (one, sound) = (single.one, single.sound)
            self.__metadata = {
                "mpris:trackid": self.__track_id,
                "xesam:title": GLib.Variant("s", one.name),
                "xesam:artist": GLib.Variant("as", [one.who]),
                "mpris:length": GLib.Variant(
                    "x", int(sound.duration or one.duration) * 1000),
                "xesam:url": GLib.Variant("s", one.uri)}
        elif App().player.current_track.id is None or\
                self.__get_status() == "Stopped":
            self.__metadata = {"mpris:trackid": GLib.Variant(
                "o",
                "/org/mpris/MediaPlayer2/TrackList/NoTrack")}
        else:
            self.__metadata["mpris:trackid"] = self.__track_id
            track_number = App().player.current_track.number
            if track_number is None:
                track_number = 1
            self.__metadata["xesam:trackNumber"] = GLib.Variant(
                "i",
                track_number)
            self.__metadata["xesam:title"] = GLib.Variant(
                "s",
                App().player.current_track.name)
            self.__metadata["xesam:album"] = GLib.Variant(
                "s",
                App().player.current_track.album.name)
            self.__metadata["xesam:artist"] = GLib.Variant(
                "as",
                App().player.current_track.artists)
            self.__metadata["xesam:albumArtist"] = GLib.Variant(
                "as",
                App().player.current_track.album_artists)
            self.__metadata["mpris:length"] = GLib.Variant(
                "x",
                App().player.current_track.duration * 1000)
            self.__metadata["xesam:genre"] = GLib.Variant(
                "as",
                App().player.current_track.genres)
            self.__metadata["xesam:url"] = GLib.Variant(
                "s",
                App().player.current_track.uri)
            self.__metadata["xesam:userRating"] = GLib.Variant(
                "d",
                App().player.current_track.rate / 5)
            cover_path = App().album_art.get_cache_path(
                    App().player.current_track.album,
                    ArtSize.MPRIS, ArtSize.MPRIS)
            if cover_path is not None:
                self.__metadata["mpris:artUrl"] = GLib.Variant(
                    "s",
                    GLib.filename_to_uri(cover_path))

    def __on_seeked(self, player, position):
        self.Seeked(position * 1000)

    def __on_single_changed(self, single):
        """
            Another file plays by itself, it stands still or goes on, or
            it was closed and the music is what there is again
        """
        if single.is_open and single.one is not self.__single:
            self.__track_id = self.__get_media_id(0)
        elif not single.is_open and self.__single is not None:
            self.__track_id = self.__get_media_id(self.__lollypop_id)
        self.__single = single.one
        self.__update_metadata()
        try:
            self.PropertiesChanged(self.__MPRIS_PLAYER_IFACE, {
                "Metadata": GLib.Variant("a{sv}", self.__metadata),
                "PlaybackStatus": GLib.Variant("s", self.__get_status()),
                "CanGoNext": self.Get(None, "CanGoNext"),
                "CanGoPrevious": self.Get(None, "CanGoPrevious")}, [])
        except Exception as e:
            Logger.error("MPRIS::__on_single_changed(): %s" % e)

    def __on_volume_changed(self, player, data=None):
        self.PropertiesChanged(self.__MPRIS_PLAYER_IFACE,
                               {"Volume": GLib.Variant("d",
                                                       App().player.volume), },
                               [])

    def __on_rate_changed(self, player, rated_track_id, rating):
        # We only care about the current Track's rating.
        if rated_track_id == self.__lollypop_id:
            self.__rating = rating
            self.__update_metadata()
            properties = {"Metadata": GLib.Variant("a{sv}", self.__metadata)}
            self.PropertiesChanged(self.__MPRIS_PLAYER_IFACE, properties, [])

    def __on_current_changed(self, player):
        if App().player.current_track.id is None:
            self.__lollypop_id = 0
        else:
            self.__lollypop_id = App().player.current_track.id
        # We only need to recalculate a new trackId at song changes.
        self.__track_id = self.__get_media_id(self.__lollypop_id)
        self.__rating = None
        self.__update_metadata()
        properties = {"Metadata": GLib.Variant("a{sv}", self.__metadata),
                      "CanPlay": GLib.Variant("b", True),
                      "CanPause": GLib.Variant("b", True),
                      "CanGoNext": GLib.Variant("b", True),
                      "CanGoPrevious": GLib.Variant("b", True)}
        try:
            self.PropertiesChanged(self.__MPRIS_PLAYER_IFACE, properties, [])
        except Exception as e:
            Logger.error("MPRIS::__on_current_changed(): %s" % e)

    def __on_status_changed(self, data=None):
        properties = {"PlaybackStatus": GLib.Variant("s", self.__get_status())}
        self.PropertiesChanged(self.__MPRIS_PLAYER_IFACE, properties, [])
