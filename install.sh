#!/bin/sh
# Add the app to the application menu and the desktop. Run it again after moving this folder.
set -eu

app_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
data_dir=${XDG_DATA_HOME:-$HOME/.local/share}
desktop_dir=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
launcher=$data_dir/applications/lutris-game-importer.desktop

if ! /usr/bin/python3 -c 'import gi, lutris, PIL' 2>/dev/null; then
    echo "Lutris was not found. Install it first: sudo pacman -S lutris proton-cachyos-slr" >&2
    exit 1
fi

mkdir -p "$data_dir/applications" "$desktop_dir"
cat > "$launcher" <<EOF
[Desktop Entry]
Type=Application
Name=Lutris Game Importer
Comment=Add installed games to Lutris
Comment[tr]=Kurulu oyunları Lutris'e ekler
Exec=/usr/bin/python3 "$app_dir/main.py"
Icon=$app_dir/assets/lutris-game-importer.svg
Terminal=false
Categories=Game;
StartupWMClass=lutris-game-importer
EOF
chmod 755 "$launcher"
cp "$launcher" "$desktop_dir/"
echo "Installed: $desktop_dir/lutris-game-importer.desktop"
