#!/bin/sh
set -eu

# SunsOS - Configuracao de fabrica

SKEL=/etc/skel
mkdir -p "$SKEL/.config"

# Aparencia clara
cat > "$SKEL/.config/kdeglobals" <<'EOF'
[General]
ColorScheme=BreezeLight
Name=SunsOS

[KDE]
widgetStyle=Breeze

[Icons]
Theme=SunsOS

# Tema Plasma
cat > "$SKEL/.config/plasmarc" <<'EOF'
[Theme]
name=default
EOF

# Efeitos de vidro
cat > "$SKEL/.config/kwinrc" <<'EOF'
[Plugins]
blurEnabled=true
contrastEnabled=true
EOF

# Pastas personalizadas
mkdir -p /usr/local/share/sunsos
mkdir -p "$SKEL/Pictures/SunsOS"

echo "SunsOS - Frutiger Aero" \
  > /usr/local/share/sunsos/version

chmod 644 /usr/local/share/sunsos/version
