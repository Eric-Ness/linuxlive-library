#!/bin/bash
set -e

echo "WINLUX 1.0 - Aero Edition"

# Ferramentas de personalizacao
dnf install -y \
  cinnamon \
  cinnamon-control-center \
  papirus-icon-theme \
  adwaita-icon-theme \
  dconf \
  glib2

# Pastas do WINLUX
mkdir -p /usr/share/winlux
mkdir -p /usr/share/winlux/icons
mkdir -p /usr/share/backgrounds/winlux
mkdir -p /usr/share/themes
mkdir -p /etc/dconf/profile
mkdir -p /etc/dconf/db/local.d

# Perfil de configuracoes
cat > /etc/dconf/profile/user <<'EOF'
user-db:user
system-db:local
EOF

# Configuracoes padrao
cat > /etc/dconf/db/local.d/00-winlux <<'EOF'
[org/cinnamon/desktop/interface]
gtk-theme='Adwaita'
icon-theme='Papirus'
cursor-theme='Adwaita'

[org/cinnamon/desktop/wm/preferences]
button-layout=':minimize,maximize,close'

[org/cinnamon/desktop/background]
picture-options='zoom'
EOF

dconf update

# Identidade
cat > /usr/share/winlux/version.txt <<'EOF'
WINLUX 1.0
Aero Edition
Inspired by Windows 7
Powered by Linux
EOF

echo "WINLUX preparado!"
