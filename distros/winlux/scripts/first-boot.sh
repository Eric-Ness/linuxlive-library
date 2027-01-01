#!/bin/bash
set -e

echo "WINLUX 1.0 - First Boot"

mkdir -p /var/lib/winlux

# Atualizar configuracoes
if command -v dconf >/dev/null 2>&1; then
    dconf update
fi

# Registrar configuracao
cat > /var/lib/winlux/firstboot.txt <<'EOF'
WINLUX 1.0
First boot completed
Aero Edition
EOF

echo "WINLUX pronto!"
