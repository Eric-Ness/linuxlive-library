#!/bin/sh
set -eu

# SunsOS - Primeira inicializacao

mkdir -p /var/lib/sunsos

# Identificacao da distro
cat > /var/lib/sunsos/setup-info <<'EOF'
Sistema=SunsOS
Desktop=KDE Plasma
Estilo=Frutiger Aero
Configuracao=Inicial
EOF

chmod 644 /var/lib/sunsos/setup-info

# Garante que os recursos estejam disponiveis
mkdir -p /usr/local/share/sunsos

echo "Configuracao inicial da SunsOS concluida."
