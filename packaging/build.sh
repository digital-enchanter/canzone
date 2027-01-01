#!/bin/bash
# Makes the installer (.deb) and the source archive that goes with it, into dist/ beside this source, or into the folder named.
#   packaging/build.sh [folder]
set -euo pipefail
root="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"; out="$(mkdir -p "${1:-$root/dist}" && cd "${1:-$root/dist}" && pwd)"; id=org.digitalenchanter.Canzone
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$root/lollypop/wall_theme.py"); "$root/dev/build.sh" >/dev/null
# The day in the changelog is the source's, so that whoever makes it again gets the same package
day=$(cat "$root/packaging/day" 2>/dev/null || git -C "$root" log -1 --format=%cd --date=rfc)
work=$(mktemp -d); trap 'rm -r "$work"' EXIT; D=$work/deb; S=$D/usr/share
install -d "$D/DEBIAN" "$D/usr/bin" "$S/canzone/lollypop/locales" "$S/canzone/lollypop/fonts" "$S/canzone/lollypop-schema" "$S/applications" "$S/metainfo" "$S/glib-2.0/schemas" "$S/icons/hicolor/scalable/apps" "$S/cinnamon/desklets/canzone@digitalenchanter.org" "$S/doc/canzone"
install -m 755 "$root/packaging/canzone" "$D/usr/bin/canzone"
install -m 644 "$root"/lollypop/*.py "$S/canzone/lollypop/"; install -m 644 "$root"/lollypop/locales/*.py "$S/canzone/lollypop/locales/"
install -m 644 "$root"/lollypop/fonts/*.ttf "$S/canzone/lollypop/fonts/"
install -m 644 "$root/_build/share/lollypop.gresource" "$S/canzone/"; install -m 644 "$root/_build/share/lollypop-schema/gschemas.compiled" "$S/canzone/lollypop-schema/"
install -m 644 "$root/_build/schemas/$id.gschema.xml" "$S/glib-2.0/schemas/"
install -m 644 "$root/packaging/$id.desktop" "$S/applications/"; install -m 644 "$root/packaging/$id.metainfo.xml" "$S/metainfo/"
install -m 644 "$root"/desktop-widget/{metadata.json,settings-schema.json,stylesheet.css,desklet.js} "$S/cinnamon/desklets/canzone@digitalenchanter.org/"
svg="$root/data/icons-wall/$id.svg"; install -m 644 "$svg" "$S/icons/hicolor/scalable/apps/"
for n in 16 24 32 48 64 128 256; do install -d "$S/icons/hicolor/${n}x$n/apps"
    python3 -c "import gi,sys; gi.require_version('GdkPixbuf','2.0'); from gi.repository import GdkPixbuf as G; n=int(sys.argv[2]); G.Pixbuf.new_from_file_at_scale(sys.argv[1],n,n,True).savev(sys.argv[3],'png',[],[])" "$svg" $n "$S/icons/hicolor/${n}x$n/apps/$id.png"; done
install -m 644 "$root/packaging/copyright" "$S/doc/canzone/"; install -m 644 "$root/AUTHORS" "$S/doc/canzone/"
head -1 "$root/packaging/changelog" | grep -qF "canzone ($version)" || { echo "packaging/changelog says nothing about $version"; exit 1; }
sed "s/@DAY@/$day/" "$root/packaging/changelog" | gzip -9n > "$S/doc/canzone/changelog.gz"
cat > "$D/DEBIAN/control" <<END
Package: canzone
Version: $version
Section: sound
Priority: optional
Architecture: all
Maintainer: Digital Enchanter <contact@digitalenchanter.org>
Installed-Size: $(du -sk "$D/usr" | cut -f1)
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, python3-cairo, python3-gst-1.0, python3-pil, python3-numpy, python3-mutagen, gir1.2-gtk-3.0, gir1.2-handy-1, gir1.2-gstreamer-1.0, gir1.2-gst-plugins-base-1.0, gir1.2-totemplparser-1.0, gir1.2-soup-3.0, gir1.2-secret-1, librsvg2-common, gstreamer1.0-plugins-good, gstreamer1.0-libav, dconf-gsettings-backend | gsettings-backend
Recommends: gir1.2-gudev-1.0, gstreamer1.0-plugins-ugly
Suggests: adb
Homepage: https://digitalenchanter.org/apps/canzone/
Description: your music as a wall of covers
 Canzone hangs your music on a wall. Point at a cover and it grows a
 little, click it and it plays, with its songs beside it. One line shows what
 you played, what plays now and everything that follows.
 .
 Its engine is Lollypop. Whoever used Lollypop finds the library, stars and
 playlists here at the first start; Lollypop's own stay as they are.
END
cat > "$D/DEBIAN/postinst" <<'END'
#!/bin/sh
set -e
if [ "$1" = configure ] && command -v py3compile >/dev/null 2>&1; then py3compile /usr/share/canzone || true; fi
END
cat > "$D/DEBIAN/prerm" <<'END'
#!/bin/sh
set -e
find /usr/share/canzone -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
END
chmod 755 "$D/DEBIAN/postinst" "$D/DEBIAN/prerm"
# Would it be in a stranger's menu, and start? (On 27 Dec 2026 it wouldn't have: the entry named a program that doesn't exist)
PATH="$D/usr/bin:$PATH" python3 -c "
import gi, sys; gi.require_version('GioUnix', '2.0') if gi.Repository.get_default().enumerate_versions('GioUnix') else None
from gi.repository import Gio
a = Gio.DesktopAppInfo.new_from_filename('$S/applications/$id.desktop')
assert a and a.get_name() == 'Canzone' and a.get_executable() == 'canzone' and a.get_icon().to_string() == '$id' and a.get_startup_wm_class() == '$id'"
if grep -rIil 'wallflower' "$D"; then echo "^ still carries its first name"; exit 1; fi
(cd "$D" && find usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums)
dpkg-deb --build --root-owner-group -Zxz "$D" "$out/canzone_${version}_all.deb" >/dev/null
# The source: what the package was made from, and what is needed to make it again
src=canzone-$version; install -d "$work/$src/dev"
cp -r "$root"/{lollypop,data,desktop-widget,packaging,AUTHORS,LICENSE} "$work/$src/"; rm -rf "$work/$src/data/icons"  # Lollypop's own, not used here and under another licence
[ ! -f "$work/$src/packaging/README.md" ] || mv "$work/$src/packaging/README.md" "$work/$src/README.md"
cp "$root"/dev/{build.sh,lollypop-run,clock.py} "$work/$src/dev/"; install -d "$work/$src/dev/tests"; cp "$root"/dev/tests/{test_phone.py,test_search_index.py,test_surround.py,test_order.py,test_shapes.py} "$work/$src/dev/tests/"
echo "$day" > "$work/$src/packaging/day"
find "$work/$src" -name __pycache__ -type d -prune -exec rm -r {} +
tar -C "$work" --owner=0 --group=0 --numeric-owner --sort=name -cJf "$out/$src.tar.xz" "$src"
# Nothing of whoever built it may be in either
if grep -rIliwE "$(id -un)|$(hostname)$(cd "$root" && for v in user.email user.name; do n=$(git config $v 2>/dev/null) && printf '|%s' "$n"; done)" "$D/usr" "$work/$src" | grep -vE 'AUTHORS|LICENSE'; then echo "^ names this computer or its user: not good to publish"; exit 1; fi
# Whoever gets the source must be able to make the same package from it
if [ -z "${AGAIN:-}" ]; then
    mkdir "$work/again"; tar -C "$work/again" -xf "$out/$src.tar.xz"; AGAIN=1 "$work/again/$src/packaging/build.sh" "$work/again/dist" >/dev/null
    for d in "$out" "$work/again/dist"; do dpkg-deb --fsys-tarfile "$d/canzone_${version}_all.deb" | tar -tvf - | awk '{print $1, $3, $6}' | sort | md5sum; done | uniq | wc -l | grep -qx 1 || { echo "the source makes another package"; exit 1; }
    (cd "$out" && sha256sum "canzone_${version}_all.deb" "$src.tar.xz" > SHA256SUMS); ls -la "$out"
fi
