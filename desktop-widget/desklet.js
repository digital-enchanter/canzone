// The Canzone player on the desktop: what plays, what follows, and the buttons to steer it. It asks the player over the
// message bus (its action "now" holds everything shown here, as JSON) and never waits for an answer, so the desktop can't hang on it.
// Its files: desktop-widget/ in the player's source. Install: bash desktop-widget/install.sh

const Desklet = imports.ui.desklet;
const Settings = imports.ui.settings;
const Tooltips = imports.ui.tooltips;
const Cinnamon = imports.gi.Cinnamon;
const Clutter = imports.gi.Clutter;
const Gio = imports.gi.Gio;
const GLib = imports.gi.GLib;
const Pango = imports.gi.Pango;
const St = imports.gi.St;

const PLAYER = "org.digitalenchanter.Canzone";         // its name on the bus
const PATH = "/org/digitalenchanter/Canzone";
const DESKTOP_FILE = "org.digitalenchanter.Canzone.desktop";
const ICON = "org.digitalenchanter.Canzone";
const EDGE = 34;                                          // padding and border, left and right

function clock(seconds) {
    seconds = Math.max(0, Math.floor(seconds));
    let two = n => String(n).padStart(2, "0");
    return seconds >= 3600 ? `${Math.floor(seconds / 3600)}:${two(Math.floor(seconds / 60) % 60)}:${two(seconds % 60)}` : `${Math.floor(seconds / 60)}:${two(seconds % 60)}`;
}

// What the player says, checked: it is drawn on the desktop, so nothing odd may come through
function readNow(text) {
    let data;
    try { data = JSON.parse(text || "{}"); } catch (e) { return null; }
    if (!data || !Array.isArray(data.songs) || !data.songs.length) return null;
    let colour = (c, other) => /^#[0-9a-fA-F]{6}$/.test(c) ? c : other;
    return {
        songs: data.songs.slice(0, 12).map(s => ({
            name: String(s.name || ""), artists: String(s.artists || ""), seconds: Math.max(1, Number(s.seconds) || 1),
            ground: colour(s.ground, "#2c3444"), played: colour(s.played, "#5a6680")})),
        cover: typeof data.cover === "string" ? data.cover : "", plays: data.plays === true, star: data.star === true,
        position: Math.max(0, Number(data.position) || 0), at: Number(data.at) || 0};
}

// Where the song is by now
function positionOf(now, seconds) {
    let position = now.position + (now.plays ? Math.max(0, seconds - now.at) : 0);
    return Math.min(position, now.songs[0].seconds);
}

// Where each song lies on the line: [left, width] in px. The one that plays starts at the left edge
function layOut(songs, width, minutes) {
    let scale = width / (minutes * 60), x = 0, places = [];
    for (let song of songs) {
        if (x >= width) break;
        places.push([x, Math.min(song.seconds * scale, width - x)]);
        x += song.seconds * scale;
    }
    return places;
}

class CanzoneDesklet extends Desklet.Desklet {
    constructor(metadata, deskletId) {
        super(metadata, deskletId);
        this._now = null;
        this._player = null;
        this._timerId = 0;
        this._coverShown = null;
        this._gone = false;
        this.settings = new Settings.DeskletSettings(this, metadata.uuid, deskletId);
        this.settings.bind("width", "boxWidth", () => this._applyStyle());
        this.settings.bind("background-opacity", "bgOpacity", () => this._applyStyle());
        this.settings.bind("minutes", "minutes", () => this._line.queue_repaint());
        this._build();
        this._applyStyle();
        this._show();
        this._watchId = Gio.bus_watch_name(Gio.BusType.SESSION, PLAYER, Gio.BusNameWatcherFlags.NONE, connection => this._onPlayer(connection), () => this._onNoPlayer());
    }

    on_desklet_removed(deleteConfig) {
        this._gone = true;
        this._stopTimer();
        if (this._watchId) Gio.bus_unwatch_name(this._watchId);
        this._watchId = 0;
        this._forgetPlayer();
        if (this.settings) this.settings.finalize();
    }

    // ---- the player on the bus

    _onPlayer(connection) {
        if (this._gone) return;
        this._forgetPlayer();
        // Everything the player can do, kept up to date by itself; listing it once makes it start
        this._player = Gio.DBusActionGroup.get(connection, PLAYER, PATH);
        this._ids = [
            this._player.connect("action-added", (group, name) => { if (name === "now") this._read(); }),
            this._player.connect("action-state-changed", (group, name) => { if (name === "now") this._read(); })];
        this._player.list_actions();
        this._read();
    }

    _onNoPlayer() {
        this._forgetPlayer();
        this._now = null;
        this._show();
    }

    _forgetPlayer() {
        if (this._player) for (let id of this._ids) this._player.disconnect(id);
        this._player = null;
    }

    _read() {
        let state = this._player && this._player.has_action("now") ? this._player.get_action_state("now") : null;
        this._now = state ? readNow(state.deepUnpack()) : null;
        this._show();
    }

    _ask(action, value) {
        if (this._player && this._player.has_action(action)) this._player.activate_action(action, value);
    }

    _open() {
        // Its window if it has one, else it is started
        let app = Cinnamon.AppSystem.get_default().lookup_app(DESKTOP_FILE);
        if (app && app.get_windows().length) app.activate();
        else if (app) app.open_new_window(-1);
        else this._artists.text = "Its menu entry is missing";
    }

    // ---- how it looks

    _build() {
        this._root = new St.BoxLayout({vertical: true, style_class: "canzone"});
        let top = new St.BoxLayout();
        this._cover = new St.Button({style_class: "canzone-cover", y_align: Clutter.ActorAlign.START});
        this._cover.connect("clicked", () => this._open());
        this._tip = new Tooltips.Tooltip(this._cover, "Open the player");
        top.add_child(this._cover);
        let words = new St.BoxLayout({vertical: true, style_class: "canzone-words", x_expand: true});
        this._name = new St.Label({style_class: "canzone-name"});
        this._artists = new St.Label({style_class: "canzone-artists"});
        for (let label of [this._name, this._artists]) {
            label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            words.add_child(label);
        }
        this._buttons = new St.BoxLayout({style_class: "canzone-buttons"});
        this._play = this._button("media-playback-start-symbolic", "Play", () => this._ask("shortcut", new GLib.Variant("s", "play_pause")), 20);
        this._star = this._button("non-starred-symbolic", "Give it a star", () => this._ask("star", null), 16);
        for (let button of [this._button("media-skip-backward-symbolic", "Previous", () => this._ask("shortcut", new GLib.Variant("s", "prev")), 16), this._play,
                            this._button("media-skip-forward-symbolic", "Next", () => this._ask("shortcut", new GLib.Variant("s", "next")), 16), this._star])
            this._buttons.add_child(button);
        words.add_child(this._buttons);
        top.add_child(words);
        this._root.add_child(top);
        this._line = new St.DrawingArea({style_class: "canzone-line", reactive: true});
        this._line.connect("repaint", area => this._draw(area));
        this._line.connect("button-release-event", (area, event) => this._onLine(event));
        this._root.add_child(this._line);
        this._foot = new St.Label({style_class: "canzone-foot"});
        this._foot.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._root.add_child(this._foot);
        this.setContent(this._root);
    }

    _button(icon, tip, done, size) {
        let button = new St.Button({style_class: "canzone-button", child: new St.Icon({icon_name: icon, icon_type: St.IconType.SYMBOLIC, icon_size: size})});
        button.connect("clicked", done);
        button.tip = new Tooltips.Tooltip(button, tip);
        return button;
    }

    _applyStyle() {
        let width = Math.max(300, Number(this.boxWidth) || 400) - EDGE;
        let opacity = Math.min(100, Math.max(0, Number.isFinite(Number(this.bgOpacity)) ? Number(this.bgOpacity) : 80));
        this._root.style = `width: ${width}px; background-color: rgba(6, 17, 45, ${(opacity / 100).toFixed(2)});`;
    }

    _show() {
        if (this._gone) return;
        let now = this._now;
        for (let part of [this._buttons, this._line, this._foot]) part.visible = now !== null;
        this._name.text = now ? now.songs[0].name : "Canzone";
        this._artists.text = now ? now.songs[0].artists : this._player ? "Nothing plays yet" : "Click to open the player";
        this._showCover(now ? now.cover : "");
        if (now) {
            this._play.child.icon_name = now.plays ? "media-playback-pause-symbolic" : "media-playback-start-symbolic";
            this._play.tip.set_text(now.plays ? "Pause" : "Play");
            this._star.child.icon_name = now.star ? "starred-symbolic" : "non-starred-symbolic";
            this._star.tip.set_text(now.star ? "Take its star" : "Give it a star");
            this._tick();
        }
        // The mark moves once a second, and only while something plays
        if (now && now.plays) {
            if (!this._timerId) this._timerId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => { this._tick(); return GLib.SOURCE_CONTINUE; });
        } else {
            this._stopTimer();
        }
    }

    _stopTimer() {
        if (this._timerId) GLib.source_remove(this._timerId);
        this._timerId = 0;
    }

    _tick() {
        if (!this._now) return;
        let song = this._now.songs[0], next = this._now.songs[1];
        this._foot.text = `${clock(positionOf(this._now, Date.now() / 1000))} of ${clock(song.seconds)}` +
            (next ? `   then ${next.name}${next.artists ? ", " + next.artists : ""}` : "");
        this._line.queue_repaint();
    }

    _showCover(path) {
        if (path === this._coverShown) return;
        this._coverShown = path;
        if (!path) {
            this._cover.style = null;
            this._cover.child = new St.Icon({icon_name: ICON, icon_type: St.IconType.FULLCOLOR, icon_size: 92});
            return;
        }
        this._cover.child = null;
        // Another path each time it changes, so that no old picture is taken from memory
        this._cover.style = `background-image: url("${path.replace(/["\\]/g, "")}"); background-size: cover;`;
    }

    _draw(area) {
        let cr = area.get_context();
        try {
            let [width, height] = area.get_surface_size();
            if (this._now) this._paint(cr, width, height);
        } finally {
            cr.$dispose();
        }
    }

    _paint(cr, width, height) {
        let rgb = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16) / 255);
        let minutes = Math.max(5, Number(this.minutes) || 14), places = layOut(this._now.songs, width, minutes);
        let gap = Math.max(1, Math.round(width / 180));
        places.forEach(([x, w], i) => {
            let song = this._now.songs[i];
            cr.setSourceRGB(...rgb(song.ground));
            cr.rectangle(x, 0, Math.max(1, w - gap), height);
            cr.fill();
        });
        let mark = places[0][1] * positionOf(this._now, Date.now() / 1000) / this._now.songs[0].seconds;
        cr.setSourceRGB(...rgb(this._now.songs[0].played));
        cr.rectangle(0, 0, mark, height);
        cr.fill();
        cr.setSourceRGB(1, 1, 1);
        cr.rectangle(Math.max(0, mark - gap / 2), 0, gap, height);
        cr.fill();
    }

    _onLine(event) {
        if (!this._now || event.get_button() !== 1) return Clutter.EVENT_PROPAGATE;
        let [ok, x] = this._line.transform_stage_point(...event.get_coords()), width = this._line.width;
        let places = layOut(this._now.songs, width, Math.max(5, Number(this.minutes) || 14));
        places.forEach(([left, w], i) => {
            if (!ok || x < left || x >= left + w) return;
            if (i === 0) this._ask("seek-to", new GLib.Variant("i", Math.round((x - left) / w * this._now.songs[0].seconds * 1000)));
            else this._ask("jump", new GLib.Variant("i", i));
        });
        return Clutter.EVENT_STOP;
    }
}

function main(metadata, deskletId) {
    return new CanzoneDesklet(metadata, deskletId);
}
