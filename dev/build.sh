#!/bin/bash
# Compiles what isn't Python (layout files, style, settings list) into _build/. Python needs no compiling.
# Our settings list is made from Lollypop's, so that its new versions can still be merged; Lollypop's own goes along so that the first start can read the old preferences.
set -e; cd "$(dirname "$0")/.."; B=_build; rm -rf $B; mkdir -p $B/share/lollypop-schema $B/schemas; ID=org.digitalenchanter.Canzone
cp -r data $B/data; V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' lollypop/wall_theme.py); sed -e "s/@VERSION@/$V/g; s#@PACKAGE_URL@#https://digitalenchanter.org/apps/canzone/#g" data/AboutDialog.ui.in > $B/data/AboutDialog.ui
if command -v glib-compile-resources >/dev/null; then C=(glib-compile-resources)
else R=$(ls -d /var/lib/flatpak/runtime/org.gnome.Platform/x86_64/*/*/files | sort -V | tail -1); C=("$R/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2" --library-path "$R/lib/x86_64-linux-gnu" "$R/bin/glib-compile-resources"); fi  # the tool isn't in Mint; every GNOME flatpak brings it
"${C[@]}" --sourcedir=$B/data --target=$B/share/lollypop.gresource $B/data/lollypop.gresource.xml 2>&1 | grep -v XMLLINT || true
sed -e "s/org\.gnome\.Lollypop/$ID/g; s#/org/gnome/Lollypop/#/org/digitalenchanter/Canzone/#g; s#\"AIzaSy[^\"]*\"#\"\"#; s#'AIzaSy[^']*'#''#" data/org.gnome.Lollypop.gschema.xml > $B/schemas/$ID.gschema.xml
glib-compile-schemas --strict $B/schemas; sed -e "s#\"AIzaSy[^\"]*\"#\"\"#; s#'AIzaSy[^']*'#''#" data/org.gnome.Lollypop.gschema.xml > $B/share/lollypop-schema/org.gnome.Lollypop.gschema.xml && glib-compile-schemas --strict $B/share/lollypop-schema && rm $B/share/lollypop-schema/*.xml
if grep -rq AIzaSy $B/schemas $B/share; then echo "somebody else's key is still in it"; exit 1; fi; rm -rf $B/data; test -s $B/share/lollypop.gresource && echo "built: $B"
