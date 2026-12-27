#!/bin/bash
# Copies the widget into Cinnamon's folder and reloads it if it is on the desktop already. Run it again after any change here.
#   bash install.sh           only copies it: then right-click the desktop, Add Desklets, Canzone
#   bash install.sh 750 1330  puts it on the desktop as well, there (in the screen's own pixels)
# Taking it away: right-click it, Remove from desktop.
set -euo pipefail
uuid="canzone@digitalenchanter.org"; here="$(cd "$(dirname "$0")" && pwd)"; dest="$HOME/.local/share/cinnamon/desklets/$uuid"
mkdir -p "$dest"; install -m 644 "$here"/metadata.json "$here"/desklet.js "$here"/stylesheet.css "$here"/settings-schema.json "$dest"/; echo "Copied to $dest"
now=$(gsettings get org.cinnamon enabled-desklets)
if [[ "$now" == *"$uuid"* ]]; then
    gdbus call --session --dest org.Cinnamon --object-path /org/Cinnamon --method org.Cinnamon.ReloadXlet "$uuid" "DESKLET" >/dev/null; echo "Reloaded on the desktop"
elif [ $# -eq 2 ]; then
    id=$(gsettings get org.cinnamon next-desklet-id 2>/dev/null || echo 90)
    gsettings set org.cinnamon enabled-desklets "$(python3 -c "import ast,sys; a=sys.argv[1]; l=[] if a.startswith('@as') else ast.literal_eval(a); print(l+['%s:%s:%s:%s' % tuple(sys.argv[2:6])])" "$now" "$uuid" "$id" "$1" "$2")"
    gsettings set org.cinnamon next-desklet-id $((id + 1)) 2>/dev/null || true; echo "On the desktop"
fi
