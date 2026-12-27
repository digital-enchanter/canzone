// The widget without a desktop: its own code, with stand-ins for the desktop's parts and a pretend player on a private bus.
//   dbus-run-session -- cjs desktop-widget/test.js <folder of the widget> [picture.png]
const {Gio, GLib} = imports.gi, Cairo = imports.cairo;
const here = ARGV[0], picture = ARGV[1];
let passed = 0, all = 0;
function ok(what, yes, more) { all++; if (yes) passed++; print(`${yes ? "ok  " : "FAIL"} ${what} ${more === undefined ? "" : more}`); }

class Part {
    constructor(p) { Object.assign(this, {children: [], handlers: {}, clutter_text: {}, visible: true, width: 366}, p || {}); }
    add_child(c) { this.children.push(c); }
    connect(name, f) { this.handlers[name] = f; return 1; }
    queue_repaint() { this.repaints = (this.repaints || 0) + 1; }
}
let opened = [], windows = [];
const app = {get_windows: () => windows, activate: () => opened.push("shown"), open_new_window: () => opened.push("started")};
const defaults = {width: 400, "background-opacity": 80, minutes: 14};
const stubs = {
    ui: {desklet: {Desklet: class { setContent(c) { this.content = c; } }},
         settings: {DeskletSettings: class { constructor(o) { this.o = o; } bind(k, p) { this.o[p] = defaults[k]; } finalize() { this.over = true; } }},
         tooltips: {Tooltip: class { constructor(a, t) { this.text = t; } set_text(t) { this.text = t; } }}},
    gi: {Gio, GLib, Cinnamon: {AppSystem: {get_default: () => ({lookup_app: id => id === "org.digitalenchanter.Canzone.desktop" ? app : null})}}, Pango: {EllipsizeMode: {END: 3}}, Clutter: {ActorAlign: {START: 1, CENTER: 2}, EVENT_STOP: true, EVENT_PROPAGATE: false},
         St: {BoxLayout: Part, Label: Part, Button: Part, Icon: Part, DrawingArea: Part, IconType: {SYMBOLIC: 0, FULLCOLOR: 1}}}};
const source = new TextDecoder().decode(GLib.file_get_contents(here + "/desklet.js")[1]);
const W = new Function("imports", source + "\nreturn {clock, readNow, positionOf, layOut, main};")(stubs);

ok("times are written as in the player", W.clock(65) === "1:05" && W.clock(3725) === "1:02:05");
ok("nonsense from the bus shows nothing", W.readNow("{") === null && W.readNow("[]") === null && W.readNow('{"songs":[]}') === null);
let odd = W.readNow('{"songs":[{"name":7,"seconds":"x","ground":"red;}"}],"position":-4}');
ok("odd values are put right", odd.songs[0].name === "7" && odd.songs[0].seconds === 1 && odd.songs[0].ground === "#2c3444" && odd.position === 0);
let laid = W.layOut([{seconds: 300}, {seconds: 300}, {seconds: 900}], 840, 14);
ok("songs lie on the line to scale and end at its edge", laid.length === 3 && laid[1][0] === 300 && laid[2][0] + laid[2][1] === 840, JSON.stringify(laid));

const loop = GLib.MainLoop.new(null, false), wait = ms => new Promise(r => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => { r(); return false; }));
async function run() {
    const asked = [], bus = Gio.bus_get_sync(Gio.BusType.SESSION, null), group = new Gio.SimpleActionGroup();
    const songs = [["Miarches", "Forest Swords", 383, "#3b2f4f", "#6b5596"], ["Rain", "Aalson", 236, "#24424f", "#3f7389"], ["Illusion Soul - Mixed", "Enam", 402, "#4f4126", "#897142"]]
        .map(([name, artists, seconds, ground, played]) => ({name, artists, seconds, ground, played}));
    let say = more => JSON.stringify(Object.assign({songs, cover: "/tmp/c.jpg", plays: true, star: false, position: 100, at: Date.now() / 1000}, more));
    const now = Gio.SimpleAction.new_stateful("now", null, new GLib.Variant("s", say({})));
    group.add_action(now);
    for (let [name, kind] of [["star", null], ["jump", "i"], ["seek-to", "i"], ["shortcut", "s"]]) {
        let a = Gio.SimpleAction.new(name, kind ? new GLib.VariantType(kind) : null);
        a.connect("activate", (x, v) => asked.push([name, v ? v.deepUnpack() : null]));
        group.add_action(a);
    }
    const w = W.main({uuid: "test", path: here}, 1);
    ok("without the player it offers to open it", w._name.text === "Canzone" && /open/.test(w._artists.text) && !w._buttons.visible);
    w._cover.handlers.clicked(); windows = [1]; w._cover.handlers.clicked();
    ok("a click on the picture starts it, or shows its window", opened.join() === "started,shown", opened.join());
    bus.export_action_group("/org/digitalenchanter/Canzone", group);
    let owner = Gio.bus_own_name_on_connection(bus, "org.digitalenchanter.Canzone", Gio.BusNameOwnerFlags.NONE, null, null);
    await wait(500);
    ok("the player starts: what plays is there", w._name.text === "Miarches" && w._artists.text === "Forest Swords" && w._buttons.visible, w._foot.text);
    ok("with the time and the song after it", /^1:40 of 6:23   then Rain, Aalson$/.test(w._foot.text));
    ok("and its cover", /c\.jpg/.test(w._cover.style));
    let before = w._line.repaints;
    await wait(3200);
    ok("the mark moves once a second", w._line.repaints - before >= 2 && w._line.repaints - before <= 4, w._foot.text);
    if (picture) {
        let surface = new Cairo.ImageSurface(Cairo.Format.ARGB32, 732, 60), cr = new Cairo.Context(surface);
        w._paint(cr, 732, 60); surface.writeToPNG(picture);
    }
    now.set_state(new GLib.Variant("s", say({plays: false, star: true, position: 200})));
    await wait(200);
    before = w._line.repaints;
    await wait(1300);
    ok("paused it rests: no work at all", w._line.repaints === before && w._timerId === 0 && w._play.child.icon_name === "media-playback-start-symbolic");
    ok("the star is full", w._star.child.icon_name === "starred-symbolic");
    for (let b of w._buttons.children) b.handlers.clicked();
    let press = x => { w._line.transform_stage_point = a => [true, a, 5]; w._line.handlers["button-release-event"](w._line, {get_button: () => 1, get_coords: () => [x, 5]}); };
    press(50); press(200);
    await wait(300);
    ok("every button and the line reach the player", JSON.stringify(asked) === JSON.stringify([["shortcut", "prev"], ["shortcut", "play_pause"], ["shortcut", "next"], ["star", null], ["seek-to", 114754], ["jump", 1]]), JSON.stringify(asked));
    now.set_state(new GLib.Variant("s", "{}"));
    await wait(200);
    ok("nothing plays: it says so", w._artists.text === "Nothing plays yet");
    now.set_state(new GLib.Variant("s", say({})));
    Gio.bus_unown_name(owner);
    await wait(400);
    ok("the player closes: it offers to open it again", w._name.text === "Canzone" && w._timerId === 0);
    w.on_desklet_removed(true);
    ok("taken off the desktop it leaves nothing running", w._watchId === 0 && w._player === null && w._timerId === 0 && w.settings.over);
}
run().catch(e => ok("no error", false, e + "\n" + e.stack)).then(() => { print(`${passed} of ${all} passed`); loop.quit(); });
loop.run();
