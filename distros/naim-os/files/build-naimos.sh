#!/bin/bash
# =====================================================================
#  NAIM OS - script de construction
#  Bureau XFCE style macOS + dock Plank + logo Naim OS
#  Objectif : interface graphique sous 1 Go (ISO finale compressée)
# =====================================================================
#
#  COMMENT L'UTILISER (dans l'ordre) :
#
#  1. Installe Debian 12 MINIMAL dans une machine virtuelle
#     (VirtualBox ou VMware) : décoche tout dans "tasksel",
#     garde seulement "utilitaires usuels du système".
#     Disque conseillé : 8 Go.
#
#  2. Dans la VM, mets dans le MÊME dossier :
#        build-naimos.sh
#        Naim_OS_Orbit_Logo.png
#
#  3. Lance en root :
#        su -
#        cd /chemin/du/dossier
#        bash build-naimos.sh
#
#  4. Redémarre la VM. Tu dois voir ton bureau Naim OS.
#
#  5. Crée l'ISO avec Linux Live Kit (voir le bas de ce fichier).
# =====================================================================

set -e

if [ "$(id -u)" -ne 0 ]; then
  echo "Lance ce script en root (su -)."; exit 1
fi

DIR="$(cd "$(dirname "$0")" && pwd)"
LOGO="$DIR/Naim_OS_Orbit_Logo.png"
if [ ! -f "$LOGO" ]; then
  echo "Logo introuvable : $LOGO"; exit 1
fi

USERNAME="naim"
PASSWORD="naim"      # change-le si tu veux

export DEBIAN_FRONTEND=noninteractive

echo "==> [1/8] Paquets de base (version légère, sans recommandations)"
apt-get update
apt-get install -y --no-install-recommends \
  xorg xserver-xorg-input-all \
  lightdm lightdm-gtk-greeter \
  xfce4-session xfwm4 xfce4-panel xfdesktop4 xfce4-settings \
  xfce4-whiskermenu-plugin xfce4-terminal thunar mousepad \
  plank \
  network-manager network-manager-gnome \
  fonts-inter fonts-noto-core \
  dbus-x11 policykit-1 \
  git sassc imagemagick gtk2-engines-murrine libglib2.0-dev-bin \
  ca-certificates sudo

echo "==> [2/8] Logo Naim OS"
mkdir -p /usr/share/naimos
cp "$LOGO" /usr/share/naimos/logo.png
convert "$LOGO" -background none -resize 64x64 /usr/share/naimos/logo-64.png
convert "$LOGO" -background none -resize 32x32 /usr/share/naimos/logo-32.png

echo "==> [3/8] Fond d'écran (dégradé + logo au centre)"
convert -size 1920x1080 gradient:'#0b1d4d'-'#3b82f6' \
  \( "$LOGO" -resize 420x420 \) -gravity center -composite \
  /usr/share/naimos/wallpaper.png

echo "==> [4/8] Thème macOS (WhiteSur)"
cd /tmp
rm -rf WhiteSur-gtk-theme WhiteSur-icon-theme
git clone --depth 1 https://github.com/vinceliuice/WhiteSur-gtk-theme.git
./WhiteSur-gtk-theme/install.sh -d /usr/share/themes -c Light -t blue
git clone --depth 1 https://github.com/vinceliuice/WhiteSur-icon-theme.git
./WhiteSur-icon-theme/install.sh -d /usr/share/icons
rm -rf /tmp/WhiteSur-gtk-theme /tmp/WhiteSur-icon-theme

echo "==> [5/8] Utilisateur ${USERNAME}"
if ! id "$USERNAME" >/dev/null 2>&1; then
  useradd -m -s /bin/bash -G sudo,audio,video,netdev "$USERNAME"
fi
echo "${USERNAME}:${PASSWORD}" | chpasswd

echo "==> [6/8] Configuration du bureau (barre en haut, dock en bas)"
SKEL=/etc/skel/.config
XFCONF=$SKEL/xfce4/xfconf/xfce-perchannel-xml
mkdir -p "$XFCONF" "$SKEL/autostart" "$SKEL/plank/dock1"

# --- Barre du haut : menu Naim (logo) | espace | horloge ---
cat > "$XFCONF/xfce4-panel.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfce4-panel" version="1.0">
  <property name="configver" type="int" value="2"/>
  <property name="panels" type="array">
    <value type="int" value="1"/>
    <property name="panel-1" type="empty">
      <property name="position" type="string" value="p=6;x=0;y=0"/>
      <property name="position-locked" type="bool" value="true"/>
      <property name="length" type="uint" value="100"/>
      <property name="size" type="uint" value="28"/>
      <property name="plugin-ids" type="array">
        <value type="int" value="1"/>
        <value type="int" value="2"/>
        <value type="int" value="3"/>
        <value type="int" value="4"/>
      </property>
    </property>
  </property>
  <property name="plugins" type="empty">
    <property name="plugin-1" type="string" value="whiskermenu">
      <property name="button-icon" type="string" value="/usr/share/naimos/logo-32.png"/>
      <property name="show-button-title" type="bool" value="false"/>
    </property>
    <property name="plugin-2" type="string" value="tasklist"/>
    <property name="plugin-3" type="string" value="separator">
      <property name="expand" type="bool" value="true"/>
      <property name="style" type="uint" value="0"/>
    </property>
    <property name="plugin-4" type="string" value="clock">
      <property name="digital-format" type="string" value="%a %d %b  %H:%M"/>
    </property>
  </property>
</channel>
EOF

# --- Thème, icônes, police ---
cat > "$XFCONF/xsettings.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<channel name="xsettings" version="1.0">
  <property name="Net" type="empty">
    <property name="ThemeName" type="string" value="WhiteSur-Light-blue"/>
    <property name="IconThemeName" type="string" value="WhiteSur"/>
  </property>
  <property name="Gtk" type="empty">
    <property name="FontName" type="string" value="Inter 10"/>
  </property>
</channel>
EOF

# --- Fenêtres : boutons à gauche comme sur macOS ---
cat > "$XFCONF/xfwm4.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfwm4" version="1.0">
  <property name="general" type="empty">
    <property name="theme" type="string" value="WhiteSur-Light-blue"/>
    <property name="button_layout" type="string" value="CHM|"/>
    <property name="title_alignment" type="string" value="center"/>
    <property name="use_compositing" type="bool" value="false"/>
  </property>
</channel>
EOF

# --- Fond d'écran ---
cat > "$XFCONF/xfce4-desktop.xml" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfce4-desktop" version="1.0">
  <property name="backdrop" type="empty">
    <property name="screen0" type="empty">
      <property name="monitorVirtual-1" type="empty">
        <property name="workspace0" type="empty">
          <property name="last-image" type="string" value="/usr/share/naimos/wallpaper.png"/>
          <property name="image-style" type="int" value="5"/>
        </property>
      </property>
      <property name="monitor0" type="empty">
        <property name="workspace0" type="empty">
          <property name="last-image" type="string" value="/usr/share/naimos/wallpaper.png"/>
          <property name="image-style" type="int" value="5"/>
        </property>
      </property>
    </property>
  </property>
  <property name="desktop-icons" type="empty">
    <property name="style" type="int" value="0"/>
  </property>
</channel>
EOF

# --- Dock Plank : vide au départ, se remplit quand on ouvre des applis ---
cat > "$SKEL/plank/dock1/settings" <<'EOF'
[PlankDockPreferences]
Theme=Transparent
Position=3
Alignment=3
IconSize=48
ZoomEnabled=true
ZoomPercent=150
HideMode=0
EOF

cat > "$SKEL/autostart/plank.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Dock Naim OS
Exec=plank
X-GNOME-Autostart-enabled=true
EOF

# Copie la config dans le dossier de l'utilisateur déjà créé
cp -rT /etc/skel/.config "/home/${USERNAME}/.config"
chown -R "${USERNAME}:${USERNAME}" "/home/${USERNAME}/.config"

echo "==> [7/8] Écran de connexion automatique + nom du système"
mkdir -p /etc/lightdm/lightdm.conf.d
cat > /etc/lightdm/lightdm.conf.d/50-naimos.conf <<EOF
[Seat:*]
autologin-user=${USERNAME}
autologin-user-timeout=0
user-session=xfce
EOF

cat > /etc/lightdm/lightdm-gtk-greeter.conf <<'EOF'
[greeter]
background=/usr/share/naimos/wallpaper.png
theme-name=WhiteSur-Light-blue
icon-theme-name=WhiteSur
EOF

echo "naimos" > /etc/hostname
cat > /etc/os-release <<'EOF'
PRETTY_NAME="Naim OS"
NAME="Naim OS"
ID=naimos
ID_LIKE=debian
EOF

systemctl enable lightdm || true
systemctl set-default graphical.target || true

echo "==> [8/8] Nettoyage pour rester léger"
apt-get purge -y git sassc imagemagick libglib2.0-dev-bin || true
apt-get autoremove -y --purge
apt-get clean
rm -rf /var/lib/apt/lists/* /var/cache/apt/* /tmp/* \
       /usr/share/doc/* /usr/share/man/* /usr/share/info/*
find /usr/share/locale -mindepth 1 -maxdepth 1 \
     ! -name 'fr*' ! -name 'en*' -exec rm -rf {} +

echo
echo "================================================================"
echo " Naim OS est installé. Redémarre avec :  reboot"
echo " Utilisateur : ${USERNAME}   Mot de passe : ${PASSWORD}"
echo "================================================================"

# =====================================================================
#  ÉTAPE SUIVANTE : fabriquer l'ISO avec Linux Live Kit
# =====================================================================
#  Une fois que tout marche dans la VM :
#
#    apt-get update && apt-get install -y git squashfs-tools xorriso
#    git clone https://github.com/Tomas-M/linux-live.git
#    cd linux-live
#
#  Ouvre le fichier "config" et change ces lignes :
#    LIVEKITNAME="naimos"
#    COMPRESSION=xz        <-- compression maximale, pour passer sous 1 Go
#
#  Puis lance :
#    ./build
#    ./geniso      (génère l'ISO bootable, dans /tmp)
#
#  L'ISO obtenue est celle que tu partages sur ton Drive.
#  Teste-la d'abord dans VirtualBox avant de l'envoyer sur Discord.
# =====================================================================
