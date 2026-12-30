#!/bin/sh
set -eu

# SunsOS - Dock macOS Frutiger Aero

MARKER="$HOME/.config/sunsos-dock-ready"

[ -f "$MARKER" ] && exit 0

mkdir -p "$HOME/.config"

SCRIPT=$(cat <<'EOF'
(function () {
    var old = panels();

    for (var i = old.length - 1; i >= 0; i--) {
        old[i].remove();
    }

    var dock = new Panel();

    dock.location = "bottom";
    dock.height = 64;
    dock.lengthMode = "fit";
    dock.alignment = "center";
    dock.floating = true;
    dock.opacity = "translucent";
    dock.hiding = "none";

    dock.addWidget("org.kde.plasma.kickoff");

    var tasks = dock.addWidget(
        "org.kde.plasma.icontasks"
    );

    tasks.currentConfigGroup = ["General"];

    tasks.writeConfig(
        "launchers",
        [
            "applications:org.kde.dolphin.desktop",
            "applications:org.kde.konsole.desktop",
            "applications:systemsettings.desktop"
        ].join(",")
    );

    dock.addWidget("org.kde.plasma.systemtray");
})();
EOF
)

# Aguarda o Plasma iniciar
n=0

while [ "$n" -lt 60 ]; do
    if command -v qdbus6 >/dev/null 2>&1; then
        if qdbus6 org.kde.plasmashell \
            /PlasmaShell \
            org.kde.PlasmaShell.evaluateScript \
            "$SCRIPT"
        then
            touch "$MARKER"
            exit 0
        fi
    fi

    n=$((n + 1))
    sleep 2
done

echo "Nao foi possivel configurar a dock." >&2
exit 1
