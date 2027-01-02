# Canzone

Your music as a wall of covers. A music player for Linux. Short films show it moving: [digitalenchanter.org/apps/canzone](https://digitalenchanter.org/apps/canzone/).

![Record covers all around, on the inside of a sphere, and at the right side the line of songs that play one after another](docs/sphere.jpg)

Point at a cover and it grows a little; click it and it plays, with its songs beside it. One line shows what played, what plays now and everything that follows, each song as long as it lasts. It stands at the right side of the window, or lies across the top.

| The wall | One big picture, laid from every cover | Sideways |
| --- | --- | --- |
| ![A wall of record covers](docs/wall.jpg) | ![Hundreds of small covers that together make one large cover](docs/picture.jpg) | ![The covers in rows that run to the side](docs/side.jpg) |

The equalizer is made of covers too: pull a column up, and you hear what you see.

![The equalizer: eighteen columns of small covers, some pulled up above a thin line](docs/equalizer.jpg)

A sound that isn't in your library, a download or a voice recording, opens in a small window of its own, and your music goes on when you close it.

No account, no advertising, no counting of what you do. The web is asked only when you want it: for missing covers and names, at MusicBrainz and the Cover Art Archive, for photographs of your artists, at Wikimedia Commons, and for news of a newer version, at GitHub. A record MusicBrainz doesn't know can be added there: their form opens in your browser, filled in, and you send it off yourself. The records in the pictures don't exist: they were drawn for these pictures.

## Installing

Linux Mint, Ubuntu, Debian: take `canzone_…_all.deb` from the [releases](../../releases) or from [digitalenchanter.org/apps/canzone](https://digitalenchanter.org/apps/canzone/), then

```bash
sudo apt install ./canzone_1.4.1_all.deb
```

It was made on Linux Mint 22.3, and tried on Ubuntu 22.04 and 26.04 and on Debian 13, and under KDE, Xfce and MATE. On KDE its window casts the shadow you chose for your windows, in Klassy or in Breeze. Whoever used Lollypop finds the library, the stars and the playlists here at the first start. Lollypop's own stay as they are.

Canzone for Android is on its way to Google Play. It is a program of its own, and its code is not in here.

## Where it comes from

Canzone is a changed version of [Lollypop](https://gitlab.gnome.org/World/lollypop) 1.4.49 by Cédric Bellegarde and others. This is a fork with its history: everything up to 1.4.49 is Lollypop's, change by change, under the names of those who made it. Ours begins after that. The window is new: `lollypop/wall_*.py`, with `search_index.py`, `surround.py` and the desktop widget in `desktop-widget/`. The wall's other shapes are drawn by the graphics chip: `wall_shapes.py` holds the sums, `wall_gl.py` the shaders, `wall_space.py` the mouse and the movement. The rest is Lollypop's engine, gone through from end to end for 1.1 and mended in many places; Lollypop's own window and its web services were taken out.

GNU GPL, version 3 or later; the icons are CC BY-SA 4.0 (`packaging/copyright` says what is whose). Much of the new code was written with an AI, Claude, under a person's direction.

## Building it

`packaging/build.sh` makes `dist/canzone_<version>_all.deb`. It needs `libglib2.0-dev-bin`, `gir1.2-gdkpixbuf-2.0`, `python3-gi`, `python3-pil`, `python3-numpy` and `dpkg`.

To try it without installing: `dev/build.sh`, then `GSETTINGS_SCHEMA_DIR=$PWD/_build/schemas python3 dev/lollypop-run`.

## Something broken, or an idea?

Open an [issue](../../issues), or write to contact@digitalenchanter.org.
