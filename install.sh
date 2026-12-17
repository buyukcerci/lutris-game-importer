#!/bin/sh
# Add the app to the application menu and the desktop. Run it again after moving this folder.
# The app uses the system's Lutris if it is recent enough, and Lutris' Flatpak otherwise;
# with both installed, --native or --flatpak picks one. --uninstall removes both shortcuts.
set -eu

app_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
data_dir=${XDG_DATA_HOME:-$HOME/.local/share}
desktop_dir=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
launcher=$data_dir/applications/lutris-game-importer.desktop
flatpak_id=net.lutris.Lutris

case ${1:-} in
    "") mode=auto ;;
    --native) mode=native ;;
    --flatpak) mode=flatpak ;;
    --uninstall)
        # Games already added stay in Lutris, and the settings in ~/.config/lutris-game-importer
        rm -f "$launcher" "$desktop_dir/lutris-game-importer.desktop"
        echo "Removed the app's shortcuts. Delete this folder to remove the app itself."
        exit 0
        ;;
    *)
        echo "Usage: $0 [--native | --flatpak | --uninstall]" >&2
        exit 2
        ;;
esac

# lutris_game_importer/system.py knows the distributions and which Lutris the app needs
system() {
    (cd "$app_dir" && python3 -m lutris_game_importer.system "$@")
}

native_version=$(/usr/bin/python3 -c 'import gi, PIL, lutris; print(lutris.__version__)' 2>/dev/null) || native_version=
native_ok=false
if [ -n "$native_version" ] && system supported-lutris "$native_version"; then
    native_ok=true
fi
flatpak_ok=false
if command -v flatpak >/dev/null 2>&1 && flatpak info "$flatpak_id" >/dev/null 2>&1; then
    flatpak_ok=true
fi

if [ "$mode" = auto ]; then
    if $native_ok; then
        mode=native
    elif $flatpak_ok; then
        mode=flatpak
    fi
fi

# Quote an argument for the Exec key of a .desktop file. Inside the quotes " ` $ and \ get a
# backslash, and as Exec is a string, each backslash gets another; a % is doubled, as
# it would start a field code otherwise. Plain sh, without sed, which may not be there.
exec_arg() {
    _rest=$1 _quoted=
    while [ -n "$_rest" ]; do
        _tail=${_rest#?}
        _char=${_rest%"$_tail"}
        _rest=$_tail
        case $_char in
            \\) _char='\\\\' ;;
            '"' | '`' | '$') _char="\\\\$_char" ;;
            %) _char=%% ;;
        esac
        _quoted=$_quoted$_char
    done
    printf '"%s"' "$_quoted"
}

# The same for a key of the kind string, where only the backslash is special
desktop_string() {
    _rest=$1 _escaped=
    while [ -n "$_rest" ]; do
        _tail=${_rest#?}
        _char=${_rest%"$_tail"}
        _rest=$_tail
        [ "$_char" = '\' ] && _char='\\'
        _escaped=$_escaped$_char
    done
    printf '%s' "$_escaped"
}

if [ "$mode" = flatpak ] && $flatpak_ok; then
    # The app runs inside Lutris' Flatpak, with its Python and Lutris modules. The
    # Flatpak sees the home folder already; this lets it read the app from anywhere.
    exec_line="flatpak run --command=python3 $(exec_arg "--filesystem=$app_dir:ro") $flatpak_id $(exec_arg "$app_dir/main.py")"
    lutris_kind="Lutris' Flatpak"
elif [ "$mode" = native ] && $native_ok; then
    exec_line="/usr/bin/python3 $(exec_arg "$app_dir/main.py")"
    lutris_kind="the system's Lutris"
elif [ "$mode" = flatpak ]; then
    echo "Lutris' Flatpak was not found. Install it first: flatpak install flathub $flatpak_id" >&2
    exit 1
else
    if [ -n "$native_version" ]; then
        echo "Lutris $native_version is too old for this app." >&2
    else
        echo "Lutris was not found." >&2
    fi
    if command -v python3 >/dev/null 2>&1; then
        hint=$(system lutris-hint)
        echo "Install a recent one first: $hint" >&2
        if [ -n "$native_version" ] && [ "$hint" != "flatpak install flathub $flatpak_id" ]; then
            # The distribution's package may still be too old on some releases and derivatives
            echo "If your distribution has no newer Lutris, use its Flatpak: flatpak install flathub $flatpak_id" >&2
        fi
    else
        echo "Install a recent one first: flatpak install flathub $flatpak_id" >&2
    fi
    exit 1
fi

mkdir -p "$data_dir/applications" "$desktop_dir"
cat > "$launcher" <<EOF
[Desktop Entry]
Type=Application
Name=Lutris Game Importer
Comment=Add installed games to Lutris
Comment[tr]=Kurulu oyunları Lutris'e ekler
Exec=$exec_line
Icon=$(desktop_string "$app_dir/assets/lutris-game-importer.svg")
Terminal=false
Categories=Game;
StartupWMClass=lutris-game-importer
EOF
chmod 755 "$launcher"
cp "$launcher" "$desktop_dir/"
echo "Installed for $lutris_kind: $desktop_dir/lutris-game-importer.desktop"
