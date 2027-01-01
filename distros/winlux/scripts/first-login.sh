#!/bin/bash

echo "WINLUX Aero Desktop"

# Confirmar ambiente grafico
if ! command -v gsettings >/dev/null 2>&1; then
    exit 0
fi

# Tema de icones
if [ -d /usr/share/icons/Papirus ]; then
    gsettings set \
      org.cinnamon.desktop.interface \
      icon-theme 'Papirus'
fi

# Tema claro
gsettings set \
  org.cinnamon.desktop.interface \
  gtk-theme 'Adwaita'

# Botoes de janelas
gsettings set \
  org.cinnamon.desktop.wm.preferences \
  button-layout ':minimize,maximize,close'

# Papel de parede
WALL="/usr/share/backgrounds/winlux/aero.jpg"

if [ -f "$WALL" ]; then
    gsettings set \
      org.cinnamon.desktop.background \
      picture-uri "file://$WALL"
fi

echo "WINLUX 1.0 configurado!"
